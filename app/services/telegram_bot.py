from __future__ import annotations

import asyncio
import hashlib
import html
import ipaddress
import re
import secrets
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import urlparse

import httpx
import structlog
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_sync_db
from app.models.notification import NotificationChannel, UserChannel
from app.models.user import User, UserToken

logger = structlog.get_logger(__name__)
settings = get_settings()

PURPOSE = "telegram"
_bot_username: Optional[str] = None


class TelegramError(RuntimeError):
    def __init__(self, message: str, status: int = 0, permanent: bool = False):
        super().__init__(message)
        self.status, self.permanent = status, permanent


def configured() -> bool:
    return bool(settings.telegram_bot_token)


def _url(method: str) -> str:
    return f"{settings.telegram_api_base.rstrip('/')}/bot{settings.telegram_bot_token}/{method}"


async def call(method: str, payload: Optional[dict] = None, timeout: float = 15) -> dict:
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(_url(method), json=payload or {})
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code != 200 or not data.get("ok"):
        desc = data.get("description") or f"HTTP {r.status_code}"
        raise TelegramError(desc, r.status_code, permanent=400 <= r.status_code < 500 and r.status_code != 429)
    return data.get("result")


async def bot_username() -> Optional[str]:
    global _bot_username
    if _bot_username or not configured():
        return _bot_username
    try:
        _bot_username = (await call("getMe")).get("username")
    except Exception as e:
        logger.warning("telegram_getme_failed", error=str(e))
    return _bot_username


def is_public_url(url: Optional[str]) -> bool:
    """Telegram не приймає кнопки на localhost / приватні адреси."""
    if not url:
        return False
    host = (urlparse(url).hostname or "").lower()
    if not host or host == "localhost" or host.endswith(".local") or "." not in host:
        return False
    try:
        ip = ipaddress.ip_address(host)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local)
    except ValueError:
        return True


ROUTE_RE = re.compile(r"^🧭 Маршрут: (https://www\.google\.com/maps/\S+)$", re.M)


def split_route(message: str) -> tuple[str, Optional[str]]:
    m = ROUTE_RE.search(message or "")
    if not m:
        return message, None
    return ROUTE_RE.sub("", message).strip("\n").replace("\n\n", "\n"), m.group(1)


def render(title: str, message: str, link: Optional[str]) -> dict:
    body, route = split_route(message)
    text = f"<b>{html.escape(title)}</b>\n\n{html.escape(body)}"
    if route:
        text += f'\n🧭 <a href="{html.escape(route, quote=True)}">Прокласти маршрут у Google Maps</a>'
    payload: dict = {"text": text[:4096], "parse_mode": "HTML", "disable_web_page_preview": True}
    buttons = []
    if route:
        buttons.append({"text": "🧭 Маршрут", "url": route})
    if is_public_url(link):
        buttons.append({"text": "Відкрити в диспетчерській ↗", "url": link})
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": [buttons]}
    return payload


async def send(chat_id: str, title: str, message: str, link: Optional[str]) -> None:
    await call("sendMessage", {"chat_id": chat_id, **render(title, message, link)})


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def issue_link_code_sync(db, user_id: int) -> str:
    now = datetime.utcnow()
    for t in db.query(UserToken).filter(UserToken.user_id == user_id, UserToken.purpose == PURPOSE, UserToken.used_at.is_(None)):
        t.used_at = now
    code = secrets.token_urlsafe(24)
    db.add(UserToken(user_id=user_id, purpose=PURPOSE, token_hash=_hash(code), created_at=now,
                     expires_at=now + timedelta(minutes=settings.telegram_link_minutes)))
    db.commit()
    return code


def _telegram_channel(db) -> Optional[NotificationChannel]:
    return db.execute(select(NotificationChannel).where(NotificationChannel.channel_name.ilike("%telegram%"))).scalars().first()


def link_chat_sync(code: str, chat_id: str) -> Optional[User]:
    db = next(get_sync_db())
    try:
        now = datetime.utcnow()
        tok = db.execute(select(UserToken).where(UserToken.token_hash == _hash(code), UserToken.purpose == PURPOSE)).scalars().first()
        if tok is None or tok.used_at is not None or tok.expires_at < now:
            return None
        user = db.get(User, tok.user_id)
        ch = _telegram_channel(db)
        if user is None or ch is None or not user.is_active:
            return None
        tok.used_at = now
        uc = db.get(UserChannel, (user.user_id, ch.channel_id))
        if uc is None:
            db.add(UserChannel(user_id=user.user_id, channel_id=ch.channel_id, address=chat_id))
        else:
            uc.address = chat_id
        db.commit()
        db.refresh(user)
        return user
    finally:
        db.close()


def unlink_chat_sync(chat_id: str) -> int:
    db = next(get_sync_db())
    try:
        ch = _telegram_channel(db)
        if ch is None:
            return 0
        rows = db.query(UserChannel).filter(UserChannel.channel_id == ch.channel_id, UserChannel.address == chat_id).all()
        for r in rows:
            db.delete(r)
        db.commit()
        return len(rows)
    finally:
        db.close()


async def _reply(chat_id, text: str) -> None:
    try:
        await call("sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True})
    except Exception as e:
        logger.warning("telegram_reply_failed", error=str(e))


async def handle_update(upd: dict) -> None:
    msg = upd.get("message") or {}
    text = (msg.get("text") or "").strip()
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    if chat_id is None or not text.startswith("/"):
        return
    cmd, _, arg = text.partition(" ")
    cmd = cmd.split("@")[0].lower()
    if cmd == "/start" and arg.strip():
        user = await asyncio.to_thread(link_chat_sync, arg.strip(), str(chat_id))
        if user is None:
            await _reply(chat_id, "⚠️ Посилання недійсне або застаріло.\n\nВідкрийте <b>Профіль</b> у диспетчерській "
                                  "і натисніть «Підключити Telegram» ще раз.")
            return
        await _reply(chat_id, f"✅ <b>Готово, {html.escape(user.full_name)}!</b>\n\nСюди надходитимуть сповіщення "
                              "системи вуличного освітлення:\n🚨 нові аварії\n🛠 призначені наряди\n"
                              "✅ підтвердження закриття телеметрією\n\nВідписатися — /stop")
        logger.info("telegram_linked", user_id=user.user_id)
    elif cmd == "/start":
        await _reply(chat_id, "👋 Це бот сповіщень системи вуличного освітлення.\n\nЩоб підключитися, відкрийте "
                              "<b>Профіль</b> у диспетчерській і натисніть «Підключити Telegram».\n\n"
                              f"Ваш chat_id: <code>{chat_id}</code>")
    elif cmd == "/stop":
        n = await asyncio.to_thread(unlink_chat_sync, str(chat_id))
        await _reply(chat_id, "🔕 Сповіщення вимкнено. Підключитися знову можна з профілю." if n
                     else "Цей чат не підключено до жодного облікового запису.")
    elif cmd == "/id":
        await _reply(chat_id, f"Ваш chat_id: <code>{chat_id}</code>")


async def polling_loop() -> None:
    """Long polling getUpdates. Працює, поки застосунок запущено."""
    offset = None
    username = await bot_username()
    logger.info("telegram_polling_started", bot=username)
    while True:
        try:
            payload = {"timeout": 25, "allowed_updates": ["message"]}
            if offset is not None:
                payload["offset"] = offset
            updates = await call("getUpdates", payload, timeout=35)
            for upd in updates or []:
                offset = upd["update_id"] + 1
                try:
                    await handle_update(upd)
                except Exception as e:
                    logger.error("telegram_update_error", error=str(e))
        except asyncio.CancelledError:
            raise
        except TelegramError as e:
            logger.warning("telegram_polling_error", error=str(e), status=e.status)
            await asyncio.sleep(60 if e.status in (401, 404, 409) else 5)
        except Exception as e:
            logger.warning("telegram_polling_network", error=str(e))
            await asyncio.sleep(5)
