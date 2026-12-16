import asyncio
from dataclasses import dataclass
from typing import Optional
from datetime import datetime, timedelta
import json
from sqlalchemy import func
import structlog

from app.core.config import get_settings
from app.db.session import get_sync_db
from app.models.notification import Notification, NotificationChannel, UserChannel
from app.models.user import User

logger = structlog.get_logger(__name__)
settings = get_settings()

RETRY_WINDOW = timedelta(minutes=5)


class PermanentFailure(Exception):
    """Сповіщення неможливо доставити повторною спробою."""


async def send_notification(notification_id: int) -> bool:
    db = next(get_sync_db())
    try:
        notification = db.query(Notification).filter(Notification.notification_id == notification_id).first()
        if not notification:
            return False
        if notification.status == "sent":
            return True

        channel = db.query(NotificationChannel).filter(NotificationChannel.channel_id == notification.channel_id).first()
        if not channel:
            notification.status, notification.error = "failed", "Канал не знайдено"
            db.commit()
            return False

        uc = db.query(UserChannel).filter(
            UserChannel.user_id == notification.user_id, UserChannel.channel_id == channel.channel_id
        ).first()
        user = db.query(User).filter(User.user_id == notification.user_id).first()
        msg = _Msg(
            kind=notification.event_type or "incident_new",
            title=notification.title or "Аварія в мережі освітлення",
            message=notification.message,
            link=notification.link,
            tag=f"incident-{notification.incident_id}" if notification.incident_id else f"n-{notification.notification_id}",
        )
        ch_name = (channel.channel_name or "").strip().lower()
        permanent, success, error = False, False, None
        try:
            if not channel.is_enabled:
                raise PermanentFailure("Канал вимкнено адміністратором")
            if "telegram" in ch_name:
                await _send_telegram(msg, uc)
            elif "push" in ch_name:
                await _send_webpush(msg, uc)
            elif "mail" in ch_name:
                await _send_email(msg, uc, user)
            else:
                raise PermanentFailure(f"Невідомий тип каналу «{channel.channel_name}»")
            success = True
        except PermanentFailure as pf:
            permanent, error = True, str(pf)
            logger.warning("notification_undeliverable", notification_id=notification_id, reason=error)
        except Exception as e:
            error = str(e)[:300] or e.__class__.__name__
            logger.warning("notification_retry_later", notification_id=notification_id, channel=channel.channel_name, error=error)

        now = datetime.utcnow()
        if success:
            notification.status, notification.sent_at, notification.error = "sent", now, None
            logger.info("notification_sent", notification_id=notification_id, channel=channel.channel_name)
        else:
            notification.error = (error or "")[:300] or None
            if permanent or (notification.created_at and now - notification.created_at > RETRY_WINDOW):
                notification.status = "failed"
                logger.error("notification_failed", notification_id=notification_id, channel=channel.channel_name)
        db.commit()
        return success

    except Exception as e:
        db.rollback()
        logger.error("send_notification_error", notification_id=notification_id, error=str(e))
        return False
    finally:
        db.close()


@dataclass
class _Msg:
    kind: str
    title: str
    message: str
    link: Optional[str]
    tag: str

    @property
    def tone(self) -> str:
        from app.services.notify import TONE
        return TONE.get(self.kind, "info")


async def _send_telegram(msg: _Msg, uc: Optional[UserChannel]) -> None:
    from app.services import telegram_bot as tg

    if not tg.configured():
        raise PermanentFailure("Telegram не налаштовано на сервері (TELEGRAM_BOT_TOKEN)")
    if not uc or not (uc.address or "").strip():
        raise PermanentFailure("Не вказано chat_id Telegram")
    try:
        await tg.send(uc.address.strip(), msg.title, msg.message, msg.link)
    except tg.TelegramError as e:
        if e.permanent:
            hint = " — користувач заблокував бота або не натискав «Start»" if e.status in (400, 403) else ""
            raise PermanentFailure(f"Telegram: {e}{hint}")
        raise


def webpush_payload(msg: "_Msg") -> str:
    from app.services.telegram_bot import split_route

    body, route = split_route(msg.message)
    return json.dumps({
        "title": msg.title, "body": body, "url": msg.link or "/", "tag": msg.tag, "route": route,
        "kind": msg.kind, "tone": msg.tone, "icon": "/img/icon-192.png", "badge": "/img/badge-72.png",
        "requireInteraction": msg.kind in ("incident_new", "link_lost", "wo_assigned"),
    }, ensure_ascii=False)


async def _send_webpush(msg: _Msg, uc: Optional[UserChannel]) -> None:
    if not settings.web_push_vapid_private_key or not settings.web_push_vapid_public_key:
        raise PermanentFailure("Web Push не налаштовано на сервері (VAPID-ключі)")
    if not uc:
        raise PermanentFailure("Браузер не підписано на сповіщення")
    from pywebpush import webpush, WebPushException

    try:
        subscription_info = json.loads(uc.address)
    except ValueError:
        raise PermanentFailure("Підписка Web Push пошкоджена — увімкніть сповіщення в браузері знову")
    try:
        await asyncio.get_running_loop().run_in_executor(
            None,
            lambda: webpush(
                subscription_info=subscription_info,
                data=webpush_payload(msg),
                vapid_private_key=settings.web_push_vapid_private_key,
                vapid_claims={"sub": settings.web_push_vapid_claims_sub},
                ttl=6 * 3600,
                headers={"Urgency": "high" if msg.tone == "bad" else "normal"},
                timeout=10,
            ),
        )
    except WebPushException as e:
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status in (404, 410):
            raise PermanentFailure("Підписка браузера більше не дійсна — увімкніть сповіщення знову")
        if status and 400 <= status < 500 and status != 429:
            raise PermanentFailure(f"Сервіс push відхилив повідомлення (HTTP {status})")
        raise RuntimeError(f"Web Push: {e}")


async def _send_email(msg: _Msg, uc: Optional[UserChannel], user: Optional[User]) -> None:
    from app.services import mailer

    if not mailer.mail_configured():
        raise PermanentFailure("Пошту не налаштовано на сервері (SMTP_HOST)")
    to_email = (uc.address.strip() if uc and uc.address and "@" in uc.address else (user.email if user else None))
    if not to_email:
        raise PermanentFailure("Не вказано адресу email")
    mail = mailer.notification_mail(msg.kind, msg.title, msg.message, msg.link, msg.tone)
    await asyncio.get_running_loop().run_in_executor(None, mailer.send_mail, to_email, mail.subject, mail.text, mail.html)


async def process_notification_queue():
    db = next(get_sync_db())
    try:
        ids = [
            nid
            for (nid,) in db.query(Notification.notification_id)
            .filter(Notification.status == "queued")
            .order_by(Notification.notification_id)
            .limit(50)
            .all()
        ]
    finally:
        db.close()

    for nid in ids:
        await send_notification(nid)