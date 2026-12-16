import time
from collections import defaultdict, deque
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.schemas.user import (
    AccountMailResult, ActivateRequest, ForgotPasswordRequest, PasswordChange, RefreshRequest,
    ResendActivationRequest, ResetPasswordRequest, RoleRead, SetupStatus, Token, TokenInfo,
    UserCreate, UserCreated, UserLogin, UserRead, UserUpdate,
)
from app.core.config import get_settings
from app.services import account_tokens as tokens
from app.services import mailer
from app.schemas.common import MessageResponse
from app.services.auth_service import AccountNotActivated, AuthService
from app.services.audit import log_audit
from app.core.security import (
    get_password_hash,
    get_current_active_user,
    decode_token,
    oauth2_scheme_optional,
    password_problem,
    require_admin,
    token_revoked,
)
from app.models.user import User, Role
import structlog

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["Автентифікація"])
settings = get_settings()


_hits: dict[str, deque] = defaultdict(deque)


def _rate_limit(request: Request, bucket: str, limit: int, window_sec: int) -> None:
    ip = request.client.host if request.client else "?"
    key = f"{bucket}:{ip}"
    now = time.monotonic()
    q = _hits[key]
    while q and now - q[0] > window_sec:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(status_code=429, detail="Забагато запитів. Спробуйте пізніше.")
    q.append(now)


def _send_mail_safe(to: str, mail: "mailer.Mail", log_link: str | None = None) -> bool:
    try:
        mailer.send_mail(to, mail.subject, mail.text, mail.html)
        return True
    except mailer.MailNotConfigured:
        if settings.is_development and log_link:
            logger.warning("mail_not_configured_dev_link", to=to, subject=mail.subject, link=log_link)
        else:
            logger.warning("mail_not_configured", to=to, subject=mail.subject)
    except Exception as exc:
        logger.error("mail_send_failed", to=to, subject=mail.subject, error=str(exc))
    return False


async def _find_by_login_or_email(db: AsyncSession, value: str) -> list[User]:
    v = value.strip()
    res = await db.execute(
        select(User).where(or_(User.login == v, User.email == v)).limit(5)
    )
    return list(res.scalars().all())


def _needs_password(user: User) -> bool:
    return (user.password_hash or "").startswith("!")


def _activation_mail(user: User, token: str) -> "mailer.Mail":
    return mailer.activation_mail(
        user.full_name, user.login, tokens.activation_url(token),
        settings.activation_token_hours, _needs_password(user),
    )


async def _get_admin_role_id(db: AsyncSession) -> int:
    result = await db.execute(select(Role).where(Role.role_id == 1))
    role = result.scalar_one_or_none()
    if not role:
        result = await db.execute(select(Role).where(Role.role_name == "Адміністратор"))
        role = result.scalar_one_or_none()
    if not role:
        role = Role(
            role_name="Адміністратор",
            description="Керування користувачами, ролями, сценами та порогами",
        )
        db.add(role)
        await db.flush()
    return role.role_id


async def _users_exist(db: AsyncSession) -> bool:
    result = await db.execute(select(User.user_id).limit(1))
    return result.scalar_one_or_none() is not None


async def get_current_user_optional(
    token: str = Depends(oauth2_scheme_optional),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    if not token:
        return None
    try:
        payload = decode_token(token)
        if payload.type != "access":
            return None
        result = await db.execute(
            select(User).options(selectinload(User.role)).where(User.user_id == int(payload.sub))
        )
        user = result.scalar_one_or_none()
        if user is None or not user.is_active:
            return None
        return user
    except Exception:
        return None


@router.get("/setup-status", response_model=SetupStatus)
async def setup_status(db: AsyncSession = Depends(get_db)):
    return SetupStatus(
        needs_first_admin=not await _users_exist(db),
        email_enabled=mailer.mail_configured(),
        activation_required=settings.email_activation_required,
    )


@router.post("/register", response_model=UserCreated, status_code=status.HTTP_201_CREATED)
async def register(
    user_data: UserCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    """Реєстрація першого адміністратора (без токена) або нового користувача (тільки Адміністратор).
    Новий користувач (якщо EMAIL_ACTIVATION_REQUIRED) отримує лист з посиланням активації; якщо пароль
    не задано адміністратором — користувач задає його сам на сторінці активації.
    """
    auth_service = AuthService(db)
    is_first_user = not await _users_exist(db)

    if is_first_user:
        if current_user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Перший користувач реєструється без автентифікації. Вийдіть з системи.",
            )
        user_data.role_id = await _get_admin_role_id(db)
        user_data.is_active = True
        if not user_data.password:
            raise HTTPException(status_code=400, detail="Для першого адміністратора потрібен пароль")
    else:
        if not current_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Для реєстрації потрібно увійти в систему",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not current_user.role or current_user.role.role_name != "Адміністратор":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Тільки адміністратор може реєструвати нових користувачів",
            )

    activation = (not is_first_user) and (settings.email_activation_required or not user_data.password)
    if activation and not user_data.email:
        raise HTTPException(status_code=400, detail="Для активації через пошту вкажіть email користувача")

    try:
        user = await auth_service.register(user_data, email_verified=not activation)
        result = UserCreated(**user.model_dump(), activation_required=activation)
        if activation:
            db_user = (await db.execute(select(User).where(User.user_id == user.user_id))).scalar_one()
            token = await tokens.issue_token(db, db_user, tokens.PURPOSE_ACTIVATE)
            await db.commit()
            link = tokens.activation_url(token)
            result.mail_sent = await run_in_threadpool(_send_mail_safe, db_user.email, _activation_mail(db_user, token), link)
            if not result.mail_sent:
                result.activation_link = link
        await log_audit(
            db,
            current_user.user_id if current_user else user.user_id,
            "register_user",
            "User",
            user.user_id,
            {"login": user.login, "role_id": user.role_id, "activation_mail": result.mail_sent if activation else None},
        )
        await db.commit()
        return result
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        await db.rollback()
        logger.exception("register_failed", error=str(e), login=getattr(user_data, "login", None))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Реєстрація не вдалася: {str(e)}",
        )


@router.post("/login", response_model=Token)
async def login(form_data: UserLogin, db: AsyncSession = Depends(get_db)):
    """Логін користувача."""
    auth_service = AuthService(db)
    try:
        token = await auth_service.login(form_data.login, form_data.password)
        uid = int(decode_token(token.access_token).sub)
        await log_audit(db, uid, "login", "User", uid)
        await db.commit()
        return token
    except AccountNotActivated as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.post("/refresh", response_model=Token)
async def refresh_token(
    body: RefreshRequest | None = None,
    refresh_token: str | None = Query(None, description="Застаріле: передавайте refresh_token у тілі запиту"),
    db: AsyncSession = Depends(get_db),
):
    token = (body.refresh_token if body else None) or refresh_token
    if not token:
        raise HTTPException(status_code=422, detail="Не передано refresh_token")
    auth_service = AuthService(db)
    try:
        return await auth_service.refresh_tokens(token)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.get("/me", response_model=UserRead)
async def get_current_user_info(current_user: User = Depends(get_current_active_user)):
    return UserRead.model_validate(current_user)


@router.post("/change-password", response_model=Token)
async def change_password(
    data: PasswordChange,
    background: BackgroundTasks,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
):
    auth_service = AuthService(db)
    try:
        await auth_service.change_password(current_user.user_id, data.old_password, data.new_password)
        await log_audit(db, current_user.user_id, "change_password", "User", current_user.user_id)
        await db.commit()
        if current_user.email:
            background.add_task(_send_mail_safe, current_user.email,
                                mailer.password_changed_mail(current_user.full_name, current_user.login))
        return await auth_service.issue_tokens_for(current_user.user_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/roles", response_model=list[RoleRead])
async def list_roles(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    res = await db.execute(select(Role).order_by(Role.role_id))
    return [RoleRead.model_validate(r) for r in res.scalars().all()]


@router.get("/users", response_model=list[UserRead])
async def list_users(
    role_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    q = select(User).options(selectinload(User.role)).order_by(User.user_id)
    if role_id is not None:
        q = q.where(User.role_id == role_id)
    res = await db.execute(q)
    return [UserRead.model_validate(u) for u in res.scalars().all()]


@router.patch("/users/{user_id}", response_model=UserRead)
async def update_user(
    user_id: int,
    user_data: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    res = await db.execute(select(User).options(selectinload(User.role)).where(User.user_id == user_id))
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")

    updates = user_data.model_dump(exclude_unset=True)
    if user.user_id == current_user.user_id and (
        updates.get("is_active") is False
        or ("role_id" in updates and updates["role_id"] != user.role_id)
    ):
        raise HTTPException(status_code=400, detail="Не можна деактивувати себе або змінити власну роль")
    if "role_id" in updates:
        role = (await db.execute(select(Role).where(Role.role_id == updates["role_id"]))).scalar_one_or_none()
        if role is None:
            raise HTTPException(status_code=400, detail="Роль не знайдена")

    if updates.get("email") and updates["email"] != user.email:
        dup = (await db.execute(select(User.user_id).where(User.email == updates["email"], User.user_id != user_id))).first()
        if dup:
            raise HTTPException(status_code=400, detail="Користувач з таким email вже існує")
    password = updates.pop("password", None)
    unlock = updates.pop("unlock", None)
    email_verified = updates.pop("email_verified", None)
    if password:
        problem = password_problem(password, user.login)
        if problem:
            raise HTTPException(status_code=400, detail=problem)
    for k, v in updates.items():
        setattr(user, k, v)
    if password:
        user.password_hash = get_password_hash(password)
        user.password_changed_at = datetime.utcnow()
    if email_verified is True and user.email_verified_at is None:
        user.email_verified_at = datetime.utcnow()
    if password or unlock:
        user.failed_login_attempts = 0
        user.lockout_until = None

    audit_details = dict(updates)
    if password:
        audit_details["password_reset"] = True
    if unlock:
        audit_details["unlocked"] = True
    if email_verified:
        audit_details["email_verified_manually"] = True
    await log_audit(db, current_user.user_id, "update_user", "User", user_id, audit_details)
    await db.commit()
    await db.refresh(user)
    return UserRead.model_validate(user)


_GENERIC_SENT = (
    "Якщо обліковий запис з такими даними існує і має email, ми надіслали на нього лист. "
    "Перевірте пошту (і папку «Спам»)."
)


@router.post("/password/forgot", response_model=MessageResponse)
async def forgot_password(
    data: ForgotPasswordRequest,
    request: Request,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    _rate_limit(request, "forgot", limit=5, window_sec=600)
    for user in await _find_by_login_or_email(db, data.login_or_email):
        if not user.is_active or not user.email:
            continue
        last = await tokens.last_issued_at(db, user.user_id, tokens.PURPOSE_RESET)
        if last and datetime.utcnow() - last < timedelta(seconds=settings.password_reset_resend_seconds):
            continue
        token = await tokens.issue_token(db, user, tokens.PURPOSE_RESET)
        await log_audit(db, None, "password_reset_requested", "User", user.user_id,
                        {"ip": request.client.host if request.client else None})
        await db.commit()
        link = tokens.reset_url(token)
        background.add_task(_send_mail_safe, user.email,
                            mailer.reset_mail(user.full_name, user.login, link, settings.password_reset_token_minutes),
                            link)
    return MessageResponse(message=_GENERIC_SENT)


@router.get("/password/reset/{token}", response_model=TokenInfo)
async def check_reset_token(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    _rate_limit(request, "token_check", limit=30, window_sec=600)
    row = await tokens.find_valid(db, token, tokens.PURPOSE_RESET)
    if not row or not row.user.is_active:
        raise HTTPException(status_code=400, detail="Посилання недійсне або термін його дії минув. Надішліть запит ще раз.")
    return TokenInfo(login=row.user.login, full_name=row.user.full_name, expires_at=row.expires_at)


@router.post("/password/reset", response_model=MessageResponse)
async def reset_password(
    data: ResetPasswordRequest,
    request: Request,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    _rate_limit(request, "reset", limit=10, window_sec=600)
    row = await tokens.find_valid(db, data.token, tokens.PURPOSE_RESET)
    if not row or not row.user.is_active:
        raise HTTPException(status_code=400, detail="Посилання недійсне або термін його дії минув. Надішліть запит ще раз.")
    user = row.user
    problem = password_problem(data.new_password, user.login)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    now = datetime.utcnow()
    user.password_hash = get_password_hash(data.new_password)
    user.password_changed_at = now
    user.failed_login_attempts = 0
    user.lockout_until = None
    if user.email_verified_at is None:
        user.email_verified_at = now
    row.used_at = now
    await log_audit(db, user.user_id, "password_reset", "User", user.user_id,
                    {"ip": request.client.host if request.client else None})
    await db.commit()
    if user.email:
        background.add_task(_send_mail_safe, user.email, mailer.password_changed_mail(user.full_name, user.login))
    return MessageResponse(message="Пароль змінено. Тепер можна увійти з новим паролем.")


@router.get("/activation/{token}", response_model=TokenInfo)
async def check_activation_token(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    _rate_limit(request, "token_check", limit=30, window_sec=600)
    row = await tokens.find_valid(db, token, tokens.PURPOSE_ACTIVATE)
    if not row:
        raise HTTPException(status_code=400, detail="Посилання активації недійсне або прострочене. Попросіть надіслати лист ще раз.")
    return TokenInfo(login=row.user.login, full_name=row.user.full_name,
                     needs_password=_needs_password(row.user), expires_at=row.expires_at)


@router.post("/activate", response_model=MessageResponse)
async def activate_account(data: ActivateRequest, request: Request, db: AsyncSession = Depends(get_db)):
    _rate_limit(request, "activate", limit=10, window_sec=600)
    row = await tokens.find_valid(db, data.token, tokens.PURPOSE_ACTIVATE)
    if not row:
        raise HTTPException(status_code=400, detail="Посилання активації недійсне або прострочене. Попросіть надіслати лист ще раз.")
    user = row.user
    now = datetime.utcnow()
    if _needs_password(user) or data.password:
        if not data.password:
            raise HTTPException(status_code=400, detail="Задайте пароль для облікового запису")
        problem = password_problem(data.password, user.login)
        if problem:
            raise HTTPException(status_code=400, detail=problem)
        user.password_hash = get_password_hash(data.password)
        user.password_changed_at = now
    user.email_verified_at = now
    row.used_at = now
    await log_audit(db, user.user_id, "account_activated", "User", user.user_id)
    await db.commit()
    return MessageResponse(message="Обліковий запис активовано. Тепер можна увійти.")


@router.post("/activation/resend", response_model=MessageResponse)
async def resend_activation(
    data: ResendActivationRequest,
    request: Request,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Повторний лист активації (з екрана входу). Відповідь однакова для будь-якого введення."""
    _rate_limit(request, "resend", limit=5, window_sec=600)
    for user in await _find_by_login_or_email(db, data.login_or_email):
        if user.email_verified_at is not None or not user.email or not user.is_active:
            continue
        last = await tokens.last_issued_at(db, user.user_id, tokens.PURPOSE_ACTIVATE)
        if last and datetime.utcnow() - last < timedelta(seconds=settings.password_reset_resend_seconds):
            continue
        token = await tokens.issue_token(db, user, tokens.PURPOSE_ACTIVATE)
        await db.commit()
        background.add_task(_send_mail_safe, user.email, _activation_mail(user, token), tokens.activation_url(token))
    return MessageResponse(message=_GENERIC_SENT)


async def _admin_send(db: AsyncSession, admin: User, user_id: int, purpose: str) -> AccountMailResult:
    user = (await db.execute(select(User).where(User.user_id == user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Користувача не знайдено")
    if not user.email:
        raise HTTPException(status_code=400, detail="У користувача не вказано email")
    if purpose == tokens.PURPOSE_ACTIVATE and user.email_verified_at is not None:
        raise HTTPException(status_code=400, detail="Обліковий запис уже активовано")
    token = await tokens.issue_token(db, user, purpose)
    await log_audit(db, admin.user_id, f"send_{purpose}_mail", "User", user_id)
    await db.commit()
    if purpose == tokens.PURPOSE_ACTIVATE:
        link, mail = tokens.activation_url(token), _activation_mail(user, token)
        what = "Лист активації"
    else:
        link = tokens.reset_url(token)
        mail = mailer.reset_mail(user.full_name, user.login, link, settings.password_reset_token_minutes)
        what = "Лист для скидання пароля"
    sent = await run_in_threadpool(_send_mail_safe, user.email, mail, link)
    if sent:
        return AccountMailResult(message=f"{what} надіслано на {user.email}", mail_sent=True)
    return AccountMailResult(
        message=f"{what} не вдалося надіслати (SMTP не налаштовано або недоступний). Передайте посилання користувачу іншим способом.",
        mail_sent=False, link=link,
    )


@router.post("/users/{user_id}/send-activation", response_model=AccountMailResult)
async def admin_send_activation(user_id: int, db: AsyncSession = Depends(get_db),
                                current_user: User = Depends(require_admin)):
    """Надіслати (повторно) лист активації користувачу."""
    return await _admin_send(db, current_user, user_id, tokens.PURPOSE_ACTIVATE)


@router.post("/users/{user_id}/send-reset", response_model=AccountMailResult)
async def admin_send_reset(user_id: int, db: AsyncSession = Depends(get_db),
                           current_user: User = Depends(require_admin)):
    """Надіслати користувачу посилання для скидання пароля (замість того щоб задавати пароль вручну)."""
    return await _admin_send(db, current_user, user_id, tokens.PURPOSE_RESET)
