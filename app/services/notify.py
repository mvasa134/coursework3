from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.controller import Controller
from app.models.incident import Incident
from app.models.luminaire import Luminaire
from app.models.notification import Notification, NotificationChannel, UserChannel
from app.models.user import Role, User
from app.models.work_order import WorkOrder
from app.services import fault_rules as fr

logger = structlog.get_logger(__name__)
settings = get_settings()

SEVERITY_UK = {"critical": "критична", "high": "висока", "medium": "середня", "low": "низька"}
SEVERITY_DOT = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}
TONE = {
    "incident_new": "bad", "link_lost": "bad", "wo_assigned": "info", "closure_confirmed": "ok",
    "incident_auto_resolved": "ok", "link_restored": "ok", "closure_rejected": "warn", "closure_expired": "warn",
    "test": "info", "wo_incident_added": "warn",
}

STAFF_ROLES = ("Диспетчер", "Адміністратор")


@dataclass
class Event:
    kind: str
    title: str
    lines: list[str] = field(default_factory=list)
    link: Optional[str] = None
    incident_id: Optional[int] = None

    @property
    def message(self) -> str:
        return "\n".join(x for x in self.lines if x)[:1000]

    @property
    def tone(self) -> str:
        return TONE.get(self.kind, "info")


def public_url(path: str = "") -> str:
    return settings.app_public_url.rstrip("/") + path


def incident_link(incident_id: int) -> str:
    return public_url(f"/#incidents/{incident_id}")


def maps_route_url(lum: Optional[Luminaire]) -> Optional[str]:
    if lum is None or lum.latitude is None or lum.longitude is None:
        return None
    return (f"https://www.google.com/maps/dir/?api=1&destination={float(lum.latitude):.6f},{float(lum.longitude):.6f}"
            f"&travelmode=driving")


def maps_route_multi(lums: list) -> Optional[str]:
    pts = []
    seen = set()
    valid = sorted((x for x in lums if x is not None and x.latitude is not None and x.longitude is not None),
                   key=lambda x: (x.controller_id or 0, x.position_no or 0))
    for l in valid:
        key = (round(float(l.latitude), 5), round(float(l.longitude), 5))
        if key not in seen:
            seen.add(key)
            pts.append(f"{float(l.latitude):.6f},{float(l.longitude):.6f}")
    if not pts:
        return None
    if len(pts) == 1:
        return maps_route_url(valid[0])
    pts = pts[:10]
    return ("https://www.google.com/maps/dir/?api=1&destination=" + pts[-1]
            + "&waypoints=" + "%7C".join(pts[:-1]) + "&travelmode=driving")


def work_order_link(work_order_id: int) -> str:
    return public_url(f"/#work-orders/{work_order_id}")


ROUTE_PREFIX = "🧭 Маршрут: "


def num(v: Optional[float], digits: int = 2) -> str:
    if v is None:
        return "—"
    s = f"{float(v):.{digits}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(".", ",").replace("-", "−")


def local_time(dt: Optional[datetime]) -> str:
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        dt = dt.astimezone(ZoneInfo(settings.local_timezone))
    except Exception:
        pass
    return dt.strftime("%d.%m.%Y %H:%M")


def _cfg(db: Session) -> fr.FaultConfig:
    from app.models.threshold import Threshold
    from app.services.diagnostics import build_fault_config

    rows = db.execute(
        select(Threshold).where(Threshold.parameter_name.in_(["voltage", "current", "power", "temperature"]))
    ).scalars().all()
    return build_fault_config(list(rows))


def location(lum: Optional[Luminaire]) -> str:
    if lum is None:
        return "світильник невідомий"
    ctrl = lum.controller
    zone = ctrl.zone.zone_name if ctrl is not None and ctrl.zone is not None else None
    parts = [f"{zone}, опора {lum.position_no}" if zone else f"Світильник #{lum.luminaire_id}, опора {lum.position_no}"]
    if ctrl is not None:
        parts.append(f"ШУВО {ctrl.serial_number}")
    return " · ".join(parts)


def plural(n: int, one: str, few: str, many: str) -> str:
    n10, n100 = n % 10, n % 100
    word = one if n10 == 1 and n100 != 11 else few if 2 <= n10 <= 4 and not 12 <= n100 <= 14 else many
    return f"{n} {word}"


def street(lums: list) -> str:
    lums = [x for x in lums if x is not None]
    if not lums:
        return "світильник невідомий"
    zones = {x.controller.zone.zone_name for x in lums if x.controller is not None and x.controller.zone is not None}
    ctrls = sorted({x.controller.serial_number for x in lums if x.controller is not None})
    poles = sorted({x.position_no for x in lums})
    head = ", ".join(sorted(zones)) or "Світильники"
    out = f"{head}, опор{'а' if len(poles) == 1 else 'и'} {', '.join(map(str, poles[:12]))}{'…' if len(poles) > 12 else ''}"
    return out + (f" · ШУВО {', '.join(ctrls)}" if ctrls else "")


def measurement(db: Session, inc: Incident, lum: Optional[Luminaire], cfg: Optional[fr.FaultConfig] = None) -> Optional[str]:
    v = inc.measured_value
    if v is None:
        return None
    t = inc.incident_type
    cfg = cfg or _cfg(db)
    rated_p = float(lum.rated_power_w) if lum is not None else None
    if t in ("overvoltage", "undervoltage"):
        return f"⚡ Напруга {num(v, 1)} В (норма {num(cfg.voltage_min_v, 0)}–{num(cfg.voltage_max_v, 0)} В)"
    if t == "phase_loss":
        return f"⚡ Напруга {num(v, 1)} В (фазу втрачено: нижче {num(cfg.phase_loss_voltage_v, 0)} В)"
    if t == "short_circuit":
        hint = ""
        if rated_p:
            rated_i = fr.rated_current_a(fr.LuminaireInfo(rated_power_w=rated_p, phase=1), cfg)
            hint = f" (номінал ≈ {num(rated_i)} А, КЗ — понад {num(cfg.short_circuit_current_ratio * 100, 0)} %)"
        return f"⚡ Струм {num(v)} А{hint}"
    if t == "overcurrent":
        hint = f" (допустимо до {num(cfg.current_max_a)} А)" if cfg.current_max_a else ""
        return f"⚡ Струм {num(v)} А{hint}"
    if t == "led_failure":
        hint = f" (номінал {num(rated_p, 0)} Вт; відмова — менше {num(cfg.led_failure_power_ratio * 100, 0)} % очікуваної)" if rated_p else ""
        return f"💡 Потужність {num(v, 1)} Вт{hint}"
    if t == "overpower":
        hint = f" (допустимо до {num(cfg.power_max_w, 0)} Вт)" if cfg.power_max_w else ""
        return f"💡 Потужність {num(v, 1)} Вт{hint}"
    if t == "overheating":
        hint = f" (допустимо до {num(cfg.temperature_max_c, 0)} °C)" if cfg.temperature_max_c else ""
        return f"🌡 Температура {num(v, 1)} °C{hint}"
    if t == "no_link":
        return f"📡 Без зв’язку {num(v, 1)} год"
    return f"📏 Значення {num(v)}"


def label(inc: Incident) -> str:
    return fr.FAULT_LABELS_UK.get(inc.incident_type, inc.incident_type)


def severity_line(sev: Optional[str]) -> str:
    return f"{SEVERITY_DOT.get(sev or '', '⚪')} Критичність: {SEVERITY_UK.get(sev or '', sev or '—')}"


def _lum(db: Session, inc: Incident) -> Optional[Luminaire]:
    return inc.luminaire if inc.luminaire is not None else db.get(Luminaire, inc.luminaire_id)


def _wo(db: Session, inc: Incident) -> Optional[WorkOrder]:
    return db.get(WorkOrder, inc.work_order_id) if inc.work_order_id else None


def _wo_incidents(db: Session, wo: WorkOrder) -> list[Incident]:
    return db.query(Incident).filter(Incident.work_order_id == wo.work_order_id).order_by(Incident.incident_id).all()


def _incident_line(db: Session, inc: Incident) -> str:
    lum = _lum(db, inc)
    pos = f"опора {lum.position_no}" if lum is not None else "—"
    return f"{SEVERITY_DOT.get(inc.severity, '⚪')} #{inc.incident_id} {label(inc)} · {pos}"


def _strip(text: Optional[str], *prefixes: str) -> str:
    text = (text or "").strip()
    for p in prefixes:
        if text.startswith(p):
            text = text[len(p):].strip()
    return text[:1].upper() + text[1:] if text else text


def staff_ids(db: Session) -> set[int]:
    return set(db.execute(
        select(User.user_id).join(Role, Role.role_id == User.role_id)
        .where(Role.role_name.in_(STAFF_ROLES), User.is_active == True)
    ).scalars().all())


def queue(db: Session, user_ids: Iterable[int], ev: Event, channel_id: Optional[int] = None) -> list[Notification]:
    ids = {u for u in user_ids if u}
    if not ids:
        return []
    q = (
        select(UserChannel.user_id, UserChannel.channel_id)
        .join(NotificationChannel, NotificationChannel.channel_id == UserChannel.channel_id)
        .join(User, User.user_id == UserChannel.user_id)
        .where(UserChannel.user_id.in_(ids), NotificationChannel.is_enabled == True, User.is_active == True)
    )
    if channel_id is not None:
        q = q.where(UserChannel.channel_id == channel_id)
    out = []
    for uid, ch in db.execute(q).all():
        n = Notification(
            incident_id=ev.incident_id, user_id=uid, channel_id=ch, status="queued",
            event_type=ev.kind, title=ev.title[:200], message=ev.message or ev.title, link=(ev.link or None),
        )
        db.add(n)
        out.append(n)
    if out:
        logger.info("notifications_queued", kind=ev.kind, incident_id=ev.incident_id, count=len(out))
    return out


def build_incident_new(db: Session, inc: Incident, auto_wo: bool = False,
                       joined_wo: Optional[WorkOrder] = None) -> Event:
    lum = _lum(db, inc)
    joined = None
    if joined_wo is not None:
        n = len(_wo_incidents(db, joined_wo))
        who = f", інженер {joined_wo.assignee.full_name}" if joined_wo.assigned_to and joined_wo.assignee else ""
        joined = (f"🛠 Додано до відкритого наряду №{joined_wo.work_order_id} на цей ШУВО "
                  f"({plural(n, 'аварія', 'аварії', 'аварій')}{who})")
    lines = [
        severity_line(inc.severity),
        f"📍 {location(lum)}",
        measurement(db, inc, lum),
        "🛠 Наряд на ремонт створено автоматично — призначте інженера" if auto_wo else None,
        joined,
        f"🕒 Виявлено {local_time(inc.detected_at)}",
    ]
    return Event("incident_new", f"🚨 Аварія #{inc.incident_id}: {label(inc)}", [x for x in lines if x],
                 incident_link(inc.incident_id), inc.incident_id)


def notify_incident_new(db: Session, inc: Incident, auto_wo: bool = False,
                        joined_wo: Optional[WorkOrder] = None) -> int:
    return len(queue(db, staff_ids(db), build_incident_new(db, inc, auto_wo, joined_wo)))


def build_wo_assigned(db: Session, wo: WorkOrder, by_name: Optional[str] = None) -> Event:
    incs = _wo_incidents(db, wo)
    active = [x for x in incs if x.status != "resolved"] or incs
    lums = [_lum(db, x) for x in active]
    lines: list[Optional[str]] = []
    if len(active) == 1:
        inc, lum = active[0], lums[0]
        lines += [f"⚠️ Аварія #{inc.incident_id}: {label(inc)}", severity_line(inc.severity), f"📍 {location(lum)}",
                  measurement(db, inc, lum)]
    elif active:
        rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        top = min(active, key=lambda x: rank.get(x.severity, 9))
        lines += [f"⚠️ У наряді {plural(len(active), 'аварія', 'аварії', 'аварій')}", severity_line(top.severity),
                  f"📍 {street(lums)}"]
        lines += [_incident_line(db, x) for x in active[:5]]
        if len(active) > 5:
            lines.append(f"… і ще {len(active) - 5}")
    lines += [
        f"📝 {wo.description}" if wo.description and not wo.description.startswith("Автоматично") else None,
        f"👤 Призначив: {by_name}" if by_name else None,
        f"{ROUTE_PREFIX}{maps_route_multi(lums)}" if maps_route_multi(lums) else None,
        "✅ Після ремонту натисніть «Виконано» — система закриє наряд, коли телеметрія підтвердить норму"
        + (" на всіх світильниках" if len(active) > 1 else ""),
    ]
    first = active[0].incident_id if active else None
    return Event("wo_assigned", f"🛠 Вам призначено наряд #{wo.work_order_id}", [x for x in lines if x],
                 work_order_link(wo.work_order_id), first)


def notify_wo_assigned(db: Session, wo: WorkOrder, by_name: Optional[str] = None) -> int:
    if not wo.assigned_to:
        return 0
    return len(queue(db, [wo.assigned_to], build_wo_assigned(db, wo, by_name)))


def build_wo_incident_added(db: Session, wo: WorkOrder, inc: Incident) -> Event:
    lum = _lum(db, inc)
    incs = _wo_incidents(db, wo)
    active = [x for x in incs if x.status != "resolved"]
    lines = [
        f"⚠️ Аварія #{inc.incident_id}: {label(inc)}",
        severity_line(inc.severity),
        f"📍 {location(lum)}",
        measurement(db, inc, lum),
        f"🛠 Тепер у наряді {plural(len(active), 'незакрита аварія', 'незакриті аварії', 'незакритих аварій')}",
        f"{ROUTE_PREFIX}{maps_route_multi([_lum(db, x) for x in active])}" if active else None,
    ]
    return Event("wo_incident_added", f"➕ До наряду #{wo.work_order_id} додано аварію", [x for x in lines if x],
                 work_order_link(wo.work_order_id), inc.incident_id)


def notify_wo_incident_added(db: Session, wo: WorkOrder, inc: Incident) -> int:
    if not wo.assigned_to:
        return 0
    return len(queue(db, [wo.assigned_to], build_wo_incident_added(db, wo, inc)))


def _wo_progress(db: Session, wo: Optional[WorkOrder]) -> Optional[str]:
    """Рядок про стан наряду з кількома аваріями."""
    if wo is None:
        return None
    incs = _wo_incidents(db, wo)
    if len(incs) < 2:
        return None
    if wo.status == "closed":
        return f"🛠 Наряд #{wo.work_order_id} закрито — усунено всі аварії ({len(incs)})"
    left = sum(1 for x in incs if x.status != "resolved")
    ver = sum(1 for x in incs if x.status == "verifying")
    return f"🛠 Наряд #{wo.work_order_id}: незакритих аварій {left} з {len(incs)}" + (f", на перевірці {ver}" if ver else "")


def _closure_parties(db: Session, inc: Incident, wo: Optional[WorkOrder]) -> set[int]:
    ids = {inc.closure_requested_by} if inc.closure_requested_by else set()
    if wo is not None and wo.assigned_to:
        ids.add(wo.assigned_to)
    return ids


def build_closure(db: Session, inc: Incident, kind: str, note: str, wo: Optional[WorkOrder] = None) -> Event:
    lum = _lum(db, inc)
    head = {
        "closure_confirmed": f"✅ Аварію #{inc.incident_id} закрито",
        "closure_rejected": f"↩️ Аварія #{inc.incident_id}: запит на закриття відхилено",
        "closure_expired": f"⏱ Аварія #{inc.incident_id}: закриття не підтверджено",
    }[kind]
    body = _strip(note, "Запит на закриття відхилено:")
    lines = [f"⚠️ {label(inc)}", f"📍 {location(lum)}"]
    if kind == "closure_confirmed":
        lines.append(f"📈 {body}")
        if inc.closure_note:
            lines.append(f"🔧 Виконано: {inc.closure_note}")
    else:
        lines.append(f"📉 {body}")
        lines.append("🔁 Аварія й наряд знову «У роботі» — перевірте світильник і подайте запит повторно")
    progress = _wo_progress(db, wo)
    if progress:
        lines.append(progress)
    if kind != "closure_confirmed" and maps_route_url(lum):
        lines.append(f"{ROUTE_PREFIX}{maps_route_url(lum)}")
    return Event(kind, head, lines, incident_link(inc.incident_id), inc.incident_id)


def notify_closure(db: Session, inc: Incident, kind: str, note: str, wo: Optional[WorkOrder] = None) -> int:
    wo = wo if wo is not None else _wo(db, inc)
    return len(queue(db, _closure_parties(db, inc, wo), build_closure(db, inc, kind, note, wo)))


def notify_auto_resolved(db: Session, inc: Incident) -> int:
    lum = _lum(db, inc)
    wo = _wo(db, inc)
    closed = wo is None or wo.status == "closed"
    ev = Event(
        "incident_auto_resolved", f"✅ Аварію #{inc.incident_id} усунено: {label(inc).lower()}",
        [x for x in [
            f"📍 {location(lum)}",
            "📈 Параметри мережі повернулися в норму — аварію" + (" та наряд" if wo is not None and closed else "")
            + " закрито автоматично",
            _wo_progress(db, wo) if not closed else None,
            f"🕒 Тривала з {local_time(inc.detected_at)} до {local_time(inc.resolved_at)}"] if x],
        incident_link(inc.incident_id), inc.incident_id,
    )
    ids = staff_ids(db) | ({wo.assigned_to} if wo is not None and wo.assigned_to else set())
    return len(queue(db, ids, ev))


def _ids_text(incidents: list[Incident]) -> str:
    ids = sorted(i.incident_id for i in incidents)
    shown = ", ".join(f"#{i}" for i in ids[:6])
    return shown + (f" і ще {len(ids) - 6}" if len(ids) > 6 else "")


def notify_link_lost(db: Session, ctrl: Controller, incidents: list[Incident], hours: float) -> int:
    if not incidents:
        return 0
    zone = ctrl.zone.zone_name if ctrl.zone is not None else "—"
    ev = Event(
        "link_lost", f"📡 ШУВО {ctrl.serial_number} не виходить на зв’язок",
        [severity_line("medium"), f"📍 {zone}",
         f"💡 Без зв’язку {len(incidents)} світильник(ів) — аварії {_ids_text(incidents)}",
         f"⏳ Остання телеметрія {num(hours, 1)} год тому ({local_time(ctrl.last_seen_at)})",
         "🔌 Перевірте живлення та канал зв’язку шафи"],
        incident_link(min(i.incident_id for i in incidents)), min(i.incident_id for i in incidents),
    )
    return len(queue(db, staff_ids(db), ev))


def notify_link_restored(db: Session, ctrl: Controller, incidents: list[Incident]) -> int:
    if not incidents:
        return 0
    zone = ctrl.zone.zone_name if ctrl.zone is not None else "—"
    ev = Event(
        "link_restored", f"📶 Зв’язок з ШУВО {ctrl.serial_number} відновлено",
        [f"📍 {zone}", f"✅ Закрито аварій «немає відповіді»: {len(incidents)} ({_ids_text(incidents)})",
         f"🕒 {local_time(datetime.now(timezone.utc))}"],
        incident_link(min(i.incident_id for i in incidents)), min(i.incident_id for i in incidents),
    )
    return len(queue(db, staff_ids(db), ev))


def build_test(user: User, channel_name: str) -> Event:
    return Event(
        "test", "🔔 Тестове сповіщення",
        [f"👤 {user.full_name}",
         f"✅ Канал «{channel_name}» працює — сюди надходитимуть повідомлення про аварії",
         "🚨 Нові аварії · 🛠 призначені наряди · ✅ підтвердження закриття телеметрією",
         f"🕒 {local_time(datetime.now(timezone.utc))}"],
        public_url("/#profile"), None,
    )
