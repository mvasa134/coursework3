from __future__ import annotations

import html
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

import structlog

from app.core.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()


class MailNotConfigured(RuntimeError):
    """SMTP_HOST не задано — лист не може бути надіслано."""


def mail_configured() -> bool:
    return bool(settings.smtp_host)


def public_url(path: str = "") -> str:
    return settings.app_public_url.rstrip("/") + path


def send_mail(to: str, subject: str, text_body: str, html_body: str | None = None) -> None:
    if not mail_configured():
        raise MailNotConfigured("SMTP не налаштовано (SMTP_HOST)")

    msg = EmailMessage()
    msg["From"] = formataddr((settings.smtp_from_name, settings.smtp_from))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=settings.smtp_from.split("@")[-1] or "localhost")
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    security = (settings.smtp_security or "starttls").lower()
    ctx = ssl.create_default_context()
    if security == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=ctx)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
    try:
        server.ehlo()
        if security == "starttls":
            server.starttls(context=ctx)
            server.ehlo()
        if settings.smtp_user and settings.smtp_password:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            pass
    logger.info("mail_sent", to=to, subject=subject)


@dataclass
class Mail:
    subject: str
    text: str
    html: str


def _layout(title: str, intro_html: str, button_text: str | None = None, button_url: str | None = None,
            outro_html: str = "") -> str:
    button = ""
    link_block = ""
    if button_text and button_url:
        u = html.escape(button_url, quote=True)
        button = (
            f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:28px 0">'
            f'<tr><td style="border-radius:8px;background:#f5b301">'
            f'<a href="{u}" style="display:inline-block;padding:13px 26px;font-weight:600;font-size:15px;'
            f'color:#1b1500;text-decoration:none;border-radius:8px">{html.escape(button_text)}</a>'
            f"</td></tr></table>"
        )
        link_block = (
            '<p style="font-size:12px;color:#6b7280;margin:0 0 4px">Якщо кнопка не працює, скопіюйте посилання в браузер:</p>'
            f'<p style="font-size:12px;word-break:break-all;margin:0"><a href="{u}" style="color:#2563eb">{u}</a></p>'
        )
    return f"""<!DOCTYPE html>
<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title></head>
<body style="margin:0;padding:0;background:#f3f4f6;font-family:Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#111827">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f4f6;padding:32px 12px">
<tr><td align="center">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:14px;overflow:hidden;border:1px solid #e5e7eb">
    <tr><td style="background:#0f172a;padding:20px 28px;color:#f8fafc;font-size:16px;font-weight:600">
      <span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:#f5b301;margin-right:8px"></span>
      Вуличне освітлення · диспетчерська
    </td></tr>
    <tr><td style="padding:30px 28px 10px">
      <h1 style="font-size:21px;margin:0 0 16px;line-height:1.3">{html.escape(title)}</h1>
      <div style="font-size:15px;line-height:1.6">{intro_html}</div>
      {button}
      <div style="font-size:14px;line-height:1.6;color:#374151">{outro_html}</div>
    </td></tr>
    <tr><td style="padding:8px 28px 26px">{link_block}</td></tr>
    <tr><td style="padding:16px 28px;background:#f9fafb;border-top:1px solid #e5e7eb;font-size:12px;color:#6b7280">
      Лист надіслано автоматично, відповідати на нього не потрібно.
    </td></tr>
  </table>
</td></tr></table></body></html>"""


def activation_mail(full_name: str, login: str, url: str, hours: int, needs_password: bool) -> Mail:
    name = html.escape(full_name)
    step = "задайте пароль і " if needs_password else ""
    intro = (
        f"<p style='margin:0 0 12px'>Вітаємо, {name}!</p>"
        f"<p style='margin:0 0 12px'>Для вас створено обліковий запис у системі керування вуличним освітленням. "
        f"Ваш логін: <b>{html.escape(login)}</b>.</p>"
        f"<p style='margin:0'>Щоб почати роботу, {step}активуйте обліковий запис за посиланням нижче.</p>"
    )
    outro = f"<p style='margin:0'>Посилання дійсне {hours} год. Якщо ви не очікували цього листа — просто проігноруйте його.</p>"
    text = (
        f"Вітаємо, {full_name}!\n\n"
        f"Для вас створено обліковий запис у системі керування вуличним освітленням. Логін: {login}.\n"
        f"Щоб почати роботу, {step}активуйте обліковий запис: {url}\n\n"
        f"Посилання дійсне {hours} год."
    )
    return Mail("Активація облікового запису", text,
                _layout("Активуйте обліковий запис", intro, "Активувати обліковий запис", url, outro))


def reset_mail(full_name: str, login: str, url: str, minutes: int) -> Mail:
    intro = (
        f"<p style='margin:0 0 12px'>Вітаємо, {html.escape(full_name)}!</p>"
        f"<p style='margin:0'>Ми отримали запит на скидання пароля для облікового запису <b>{html.escape(login)}</b>. "
        f"Натисніть кнопку, щоб задати новий пароль.</p>"
    )
    outro = (
        f"<p style='margin:0 0 8px'>Посилання дійсне {minutes} хв і спрацює лише один раз. "
        f"Після зміни пароля всі активні сесії буде завершено.</p>"
        f"<p style='margin:0'>Якщо ви не надсилали запит — проігноруйте лист, ваш пароль не зміниться.</p>"
    )
    text = (
        f"Вітаємо, {full_name}!\n\nЗапит на скидання пароля для облікового запису {login}.\n"
        f"Новий пароль можна задати за посиланням (дійсне {minutes} хв): {url}\n\n"
        f"Якщо ви не надсилали запит — проігноруйте лист."
    )
    return Mail("Скидання пароля", text, _layout("Скидання пароля", intro, "Задати новий пароль", url, outro))


def password_changed_mail(full_name: str, login: str) -> Mail:
    intro = (
        f"<p style='margin:0 0 12px'>Вітаємо, {html.escape(full_name)}!</p>"
        f"<p style='margin:0'>Пароль облікового запису <b>{html.escape(login)}</b> щойно змінено. "
        f"Усі попередні сесії завершено.</p>"
    )
    outro = "<p style='margin:0'>Якщо це були не ви — негайно зверніться до адміністратора системи.</p>"
    text = (
        f"Вітаємо, {full_name}!\n\nПароль облікового запису {login} змінено, усі сесії завершено.\n"
        f"Якщо це були не ви — зверніться до адміністратора."
    )
    return Mail("Пароль змінено", text, _layout("Пароль змінено", intro, "Увійти", public_url("/"), outro))


TONE_COLORS = {"bad": "#dc2626", "warn": "#d97706", "ok": "#059669", "info": "#2563eb"}
BUTTON_TEXT = {
    "incident_new": "Відкрити аварію", "wo_assigned": "Відкрити наряд", "closure_rejected": "Відкрити аварію",
    "closure_expired": "Відкрити аварію", "closure_confirmed": "Переглянути аварію",
    "incident_auto_resolved": "Переглянути аварію", "link_lost": "Відкрити аварії", "link_restored": "Переглянути",
    "test": "Відкрити профіль",
}


def _split_icon(line: str) -> tuple[str, str]:
    """«🚨 Текст» → ("🚨", "Текст"); рядок без емодзі → ("•", рядок)."""
    head, _, rest = line.partition(" ")
    if rest and head and not head[0].isalnum():
        return head, rest
    return "•", line


def notification_mail(kind: str, title: str, message: str, link: str | None, tone: str = "info") -> Mail:
    """Лист-сповіщення: кольорова смуга за тоном події, рядки «іконка — текст», кнопка переходу."""
    color = TONE_COLORS.get(tone, TONE_COLORS["info"])
    route = None
    lines = []
    for x in message.splitlines():
        if x.startswith("🧭 Маршрут: https://"):
            route = x.split(": ", 1)[1].strip()
        elif x.strip():
            lines.append(x)
    route_btn = (
        f"<tr><td style='width:28px;padding:7px 0;font-size:16px'>🧭</td><td style='padding:7px 0'>"
        f"<a href='{html.escape(route, quote=True)}' style='color:#2563eb;font-weight:600;text-decoration:none'>"
        f"Прокласти маршрут у Google Maps →</a></td></tr>" if route else ""
    )
    rows = "".join(
        f"<tr><td style='width:28px;padding:7px 0;vertical-align:top;font-size:16px'>{html.escape(ic)}</td>"
        f"<td style='padding:7px 0;border-bottom:1px solid #f1f2f5;font-size:15px;line-height:1.5'>{html.escape(txt)}</td></tr>"
        for ic, txt in (_split_icon(x) for x in lines)
    ) + route_btn
    intro = (
        f"<div style='height:4px;background:{color};border-radius:4px;margin:0 0 18px'></div>"
        f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0'>{rows}</table>"
    )
    clean_title = _split_icon(title)[1] if _split_icon(title)[0] != "•" else title
    text = f"{title}\n\n{message}\n" + (f"\n{link}\n" if link else "")
    return Mail(title, text, _layout(clean_title, intro, BUTTON_TEXT.get(kind, "Відкрити диспетчерську") if link else None, link))


def incident_mail(message: str) -> Mail:
    return notification_mail("incident_new", "Аварія в мережі освітлення", message, public_url("/#incidents"), "bad")
