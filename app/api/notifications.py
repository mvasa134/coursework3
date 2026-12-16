from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.models.notification import NotificationChannel, UserChannel, Notification
from app.models.user import User
from app.schemas.notification import (
    NotificationChannelRead,
    UserChannelCreate,
    UserChannelRead,
    NotificationRead,
)
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_any_auth, get_current_user
from app.core.config import get_settings
from app.schemas.notification import EmailChannelSet, TestNotification, WebPushSubscription
from app.services import mailer, notify, telegram_bot
from app.services.audit import log_audit
import json
import re


router = APIRouter(prefix="/notifications", tags=["Сповіщення"])


@router.get("/channels", response_model=list[NotificationChannelRead])
async def list_notification_channels(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    result = await db.execute(
        select(NotificationChannel).where(NotificationChannel.is_enabled == True)
    )
    return [NotificationChannelRead.model_validate(c) for c in result.scalars().all()]


@router.post("/channels", response_model=NotificationChannelRead, status_code=status.HTTP_201_CREATED)
async def create_notification_channel(
    channel_name: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    existing = await db.execute(
        select(NotificationChannel).where(NotificationChannel.channel_name == channel_name)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Канал з такою назвою вже існує")

    channel = NotificationChannel(channel_name=channel_name)
    db.add(channel)
    await db.commit()
    await db.refresh(channel)
    return NotificationChannelRead.model_validate(channel)


@router.get("/my-channels", response_model=list[UserChannelRead])
async def list_my_channels(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    result = await db.execute(
        select(UserChannel)
        .options(selectinload(UserChannel.channel))
        .where(UserChannel.user_id == current_user.user_id)
    )
    out = []
    for uc in result.scalars().all():
        item = UserChannelRead.model_validate(uc)
        item.channel_name = uc.channel.channel_name if uc.channel else None
        out.append(item)
    return out


@router.post("/my-channels", response_model=UserChannelRead, status_code=status.HTTP_201_CREATED)
async def add_my_channel(
    channel_data: UserChannelCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    channel_result = await db.execute(
        select(NotificationChannel).where(NotificationChannel.channel_id == channel_data.channel_id)
    )
    if not channel_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Канал не знайдено")

    existing = await db.execute(
        select(UserChannel).where(
            UserChannel.user_id == current_user.user_id,
            UserChannel.channel_id == channel_data.channel_id,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Цей канал вже налаштований")

    user_channel = UserChannel(user_id=current_user.user_id, **channel_data.model_dump())
    db.add(user_channel)
    await db.commit()
    await db.refresh(user_channel)
    return UserChannelRead.model_validate(user_channel)


@router.delete("/my-channels/{channel_id}", response_model=MessageResponse)
async def remove_my_channel(
    channel_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Видалити канал сповіщень."""
    result = await db.execute(
        select(UserChannel).where(
            UserChannel.user_id == current_user.user_id,
            UserChannel.channel_id == channel_id,
        )
    )
    uc = result.scalar_one_or_none()
    if not uc:
        raise HTTPException(status_code=404, detail="Канал не знайдено")

    await db.delete(uc)
    await db.commit()
    return MessageResponse(message="Канал видалено")


@router.get("", response_model=PaginatedResponse[NotificationRead])
async def list_notifications(
    incident_id: int | None = Query(None),
    user_id: int | None = Query(None),
    status: str | None = Query(None, pattern="^(queued|sent|failed)$"),
    event_type: str | None = Query(None, max_length=30),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(Notification).options(
        selectinload(Notification.incident),
        selectinload(Notification.user),
        selectinload(Notification.channel),
    )

    if incident_id:
        query = query.where(Notification.incident_id == incident_id)
    if user_id:
        if current_user.role and current_user.role.role_name != "Адміністратор":
            if user_id != current_user.user_id:
                raise HTTPException(status_code=403, detail="Немає доступу до чужих сповіщень")
        query = query.where(Notification.user_id == user_id)
    elif current_user.role and current_user.role.role_name != "Адміністратор":
        query = query.where(Notification.user_id == current_user.user_id)

    if status:
        query = query.where(Notification.status == status)
    if event_type:
        query = query.where(Notification.event_type == event_type)

    query = query.order_by(Notification.created_at.desc(), Notification.notification_id.desc())

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = []
    for n in result.scalars().all():
        item = NotificationRead.model_validate(n)
        item.channel_name = n.channel.channel_name if n.channel else None
        item.user_name = n.user.full_name if n.user else None
        items.append(item)

    return PaginatedResponse.create(items, total, page, page_size)

def _kind(name: str) -> str:
    n = (name or "").lower()
    return "telegram" if "telegram" in n else "webpush" if "push" in n else "email" if "mail" in n else "other"


async def _channel_of(db: AsyncSession, kind: str) -> NotificationChannel:
    for ch in (await db.execute(select(NotificationChannel))).scalars().all():
        if _kind(ch.channel_name) == kind:
            if not ch.is_enabled:
                raise HTTPException(status_code=400, detail="Канал вимкнено адміністратором")
            return ch
    raise HTTPException(status_code=400, detail="Канал не створено в довіднику")


async def _upsert(db: AsyncSession, user_id: int, channel_id: int, address: str) -> UserChannel:
    uc = await db.get(UserChannel, (user_id, channel_id))
    if uc is None:
        uc = UserChannel(user_id=user_id, channel_id=channel_id, address=address)
        db.add(uc)
    else:
        uc.address = address
    await db.commit()
    return uc


@router.get("/capabilities")
async def channel_capabilities(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    s = get_settings()
    chans = (await db.execute(select(NotificationChannel))).scalars().all()
    mine = {uc.channel_id: uc for uc in (await db.execute(
        select(UserChannel).where(UserChannel.user_id == current_user.user_id))).scalars().all()}
    by_kind = {}
    for ch in chans:
        k = _kind(ch.channel_name)
        if k == "other" or k in by_kind:
            continue
        uc = mine.get(ch.channel_id)
        addr = uc.address if uc else None
        if k == "webpush" and addr:
            try:
                addr = re.sub(r"^https?://([^/]+).*$", r"\1", json.loads(addr).get("endpoint", ""))
            except ValueError:
                addr = "?"
        by_kind[k] = {"channel_id": ch.channel_id, "enabled": ch.is_enabled, "connected": uc is not None, "address": addr}
    tg = by_kind.setdefault("telegram", {"channel_id": None, "enabled": False, "connected": False, "address": None})
    tg.update(configured=telegram_bot.configured(), bot_username=await telegram_bot.bot_username())
    em = by_kind.setdefault("email", {"channel_id": None, "enabled": False, "connected": False, "address": None})
    em.update(configured=mailer.mail_configured(), profile_email=current_user.email)
    wp = by_kind.setdefault("webpush", {"channel_id": None, "enabled": False, "connected": False, "address": None})
    wp.update(configured=bool(s.web_push_vapid_public_key and s.web_push_vapid_private_key),
              public_key=s.web_push_vapid_public_key)
    return by_kind


@router.post("/telegram/link")
async def telegram_link(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    if not telegram_bot.configured():
        raise HTTPException(status_code=503, detail="Telegram-бот не налаштовано на сервері (TELEGRAM_BOT_TOKEN)")
    await _channel_of(db, "telegram")
    username = await telegram_bot.bot_username()
    if not username:
        raise HTTPException(status_code=503, detail="Не вдалося зв'язатися з Telegram-ботом. Перевірте TELEGRAM_BOT_TOKEN")
    uid = current_user.user_id
    code = await db.run_sync(lambda s: telegram_bot.issue_link_code_sync(s, uid))
    url = f"https://t.me/{username}?start={code}"
    qr_svg = None
    try:
        import io
        import segno

        buf = io.BytesIO()
        segno.make(url, error="m").save(buf, kind="svg", scale=4, border=2, dark="#0f172a", light="#ffffff",
                                        xmldecl=False, svgns=True, omitsize=True)
        qr_svg = buf.getvalue().decode()
    except Exception:
        pass
    return {"url": url, "qr_svg": qr_svg, "bot_username": username,
            "expires_in": get_settings().telegram_link_minutes * 60,
            "polling": get_settings().telegram_polling}


@router.put("/my-channels/webpush")
async def subscribe_webpush(sub: WebPushSubscription, db: AsyncSession = Depends(get_db),
                            current_user=Depends(get_current_user)):
    s = get_settings()
    if not (s.web_push_vapid_public_key and s.web_push_vapid_private_key):
        raise HTTPException(status_code=503, detail="Web Push не налаштовано на сервері (VAPID-ключі)")
    if not sub.endpoint.startswith("https://") or not {"p256dh", "auth"} <= set(sub.keys):
        raise HTTPException(status_code=400, detail="Некоректна підписка браузера")
    ch = await _channel_of(db, "webpush")
    await _upsert(db, current_user.user_id, ch.channel_id, json.dumps(sub.model_dump(exclude_none=True)))
    await log_audit(db, current_user.user_id, "subscribe_webpush", "UserChannel", ch.channel_id, {})
    await db.commit()
    return {"message": "Сповіщення в браузері увімкнено", "channel_id": ch.channel_id}


@router.put("/my-channels/email")
async def set_email_channel(body: EmailChannelSet, db: AsyncSession = Depends(get_db),
                            current_user=Depends(get_current_user)):
    address = (body.address or current_user.email or "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
        raise HTTPException(status_code=400, detail="Вкажіть коректну адресу email")
    ch = await _channel_of(db, "email")
    await _upsert(db, current_user.user_id, ch.channel_id, address)
    return {"message": "Сповіщення на email увімкнено", "channel_id": ch.channel_id, "address": address}


@router.post("/test")
async def send_test(body: TestNotification, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    from app.services.notifications import send_notification

    ch = await db.get(NotificationChannel, body.channel_id)
    uc = await db.get(UserChannel, (current_user.user_id, body.channel_id))
    if ch is None or uc is None:
        raise HTTPException(status_code=404, detail="Канал не підключено")
    uid, cid, name = current_user.user_id, ch.channel_id, ch.channel_name

    def _make(sync_db):
        user = sync_db.get(User, uid)
        rows = notify.queue(sync_db, [uid], notify.build_test(user, name), channel_id=cid)
        sync_db.flush()
        return rows[0].notification_id if rows else None

    nid = await db.run_sync(_make)
    await db.commit()
    if nid is None:
        raise HTTPException(status_code=400, detail="Канал вимкнено")
    ok = await send_notification(nid)
    n = (await db.execute(select(Notification).where(Notification.notification_id == nid)
                          .execution_options(populate_existing=True))).scalar_one()
    return {"ok": ok, "status": n.status, "error": n.error, "notification_id": nid}
