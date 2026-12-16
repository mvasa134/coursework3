from datetime import datetime, timedelta, timezone
from typing import Optional

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_sync_db
from app.models.incident import Incident
from app.models.luminaire import Luminaire
from app.models.notification import Notification, NotificationChannel, UserChannel
from app.models.telemetry import Telemetry
from app.models.threshold import Threshold
from app.models.user import Role, User
from app.models.work_order import WorkOrder
from app.services import fault_rules as fr
from app.services import notify
from app.services.incident_flow import (
    OPEN_INCIDENT,
    reject_closure_sync,
    refresh_luminaire_state_sync,
    resolve_incident_sync,
    MAX_WORK_ORDER_INCIDENTS,
    find_group_work_order_sync,
)
from app.services.fault_rules import FAULT_LABELS_UK, FaultConfig, LuminaireInfo, Sample

logger = structlog.get_logger(__name__)
settings = get_settings()

HISTORY_SAMPLES = 50
AUTO_RESOLVE_TYPES = {"phase_loss", "overvoltage", "undervoltage", "overheating", "overcurrent", "overpower"}


def build_fault_config(thresholds: list[Threshold]) -> FaultConfig:
    by_param = {t.parameter_name: t for t in thresholds}

    def _f(x) -> Optional[float]:
        return float(x) if x is not None else None

    v = by_param.get("voltage")
    t = by_param.get("temperature")
    i = by_param.get("current")
    p = by_param.get("power")
    return FaultConfig(
        voltage_min_v=_f(v.min_value) if v and v.min_value is not None else settings.voltage_min_v,
        voltage_max_v=_f(v.max_value) if v and v.max_value is not None else settings.voltage_max_v,
        voltage_fault_duration_sec=settings.voltage_fault_duration_sec,
        voltage_nominal_v=settings.voltage_nominal_v,
        phase_loss_voltage_v=settings.phase_loss_voltage_v,
        short_circuit_current_ratio=settings.short_circuit_current_ratio,
        led_failure_power_ratio=settings.led_failure_power_ratio,
        temperature_max_c=_f(t.max_value) if t else None,
        temperature_severity=t.severity if t else "high",
        current_max_a=_f(i.max_value) if i else None,
        current_severity=i.severity if i else "high",
        power_max_w=_f(p.max_value) if p else None,
        power_severity=p.severity if p else "medium",
    )


def _to_sample(t: Telemetry) -> Sample:
    def f(x):
        return float(x) if x is not None else None

    return Sample(
        measured_at=t.measured_at,
        voltage_v=f(t.voltage_v),
        current_a=f(t.current_a),
        power_w=f(t.power_w),
        brightness_pct=int(t.brightness_pct) if t.brightness_pct is not None else None,
        temperature_c=f(t.temperature_c),
    )


def _luminaire_info(lum: Luminaire) -> LuminaireInfo:
    return LuminaireInfo(rated_power_w=float(lum.rated_power_w), phase=int(getattr(lum, "phase", 1) or 1))


def _load_history(db: Session, telemetry: Telemetry) -> list[Sample]:
    rows = db.execute(
        select(Telemetry)
        .where(
            Telemetry.luminaire_id == telemetry.luminaire_id,
            Telemetry.measured_at < telemetry.measured_at,
        )
        .order_by(Telemetry.measured_at.desc())
        .limit(HISTORY_SAMPLES)
    ).scalars().all()
    return [_to_sample(telemetry)] + [_to_sample(r) for r in rows if r.telemetry_id != telemetry.telemetry_id]


def _lost_phases(db: Session, lum: Luminaire, current: Sample, cfg: FaultConfig) -> set[int]:
    if not fr.is_power_absent(current, cfg):
        return set()
    window = timedelta(minutes=2 * settings.telemetry_poll_interval_minutes)
    since = current.measured_at - window
    rows = db.execute(
        select(Telemetry.luminaire_id, Telemetry.voltage_v, Telemetry.measured_at, Luminaire.phase)
        .join(Luminaire, Luminaire.luminaire_id == Telemetry.luminaire_id)
        .where(Luminaire.controller_id == lum.controller_id, Telemetry.measured_at >= since)
        .order_by(Telemetry.measured_at.desc())
    ).all()
    latest: dict[int, tuple[int, float]] = {}
    for lid, volt, _at, phase in rows:
        if lid not in latest and volt is not None:
            latest[lid] = (int(phase or 1), float(volt))
    latest[lum.luminaire_id] = (int(getattr(lum, "phase", 1) or 1), float(current.voltage_v or 0.0))
    by_phase: dict[int, list[float]] = {}
    for phase, volt in latest.values():
        by_phase.setdefault(phase, []).append(volt)
    return fr.find_lost_phases(by_phase, cfg)


def _threshold_id_for(incident_type: str, thresholds: list[Threshold]) -> Optional[int]:
    param = {
        "overvoltage": "voltage",
        "undervoltage": "voltage",
        "overheating": "temperature",
        "overcurrent": "current",
        "overpower": "power",
    }.get(incident_type)
    if not param:
        return None
    thr = next((t for t in thresholds if t.parameter_name == param), None)
    return thr.threshold_id if thr else None


def check_telemetry_thresholds(telemetry: Telemetry) -> list[Incident]:
    db = next(get_sync_db())
    new_incidents: list[Incident] = []

    try:
        thresholds = db.execute(
            select(Threshold).where(Threshold.parameter_name.in_(["voltage", "current", "power", "temperature"]))
        ).scalars().all()
        cfg = build_fault_config(list(thresholds))

        luminaire = db.query(Luminaire).filter(Luminaire.luminaire_id == telemetry.luminaire_id).first()
        if luminaire is None:
            return []
        info = _luminaire_info(luminaire)

        history = _load_history(db, telemetry)
        lost = _lost_phases(db, luminaire, history[0], cfg)
        findings = fr.classify(history, info, cfg, lost)

        for finding in findings:
            exists = db.execute(
                select(Incident.incident_id).where(
                    Incident.luminaire_id == telemetry.luminaire_id,
                    Incident.incident_type == finding.incident_type,
                    Incident.status.in_(OPEN_INCIDENT),
                )
            ).first()
            if exists:
                continue

            incident = Incident(
                luminaire_id=telemetry.luminaire_id,
                threshold_id=_threshold_id_for(finding.incident_type, list(thresholds)),
                incident_type=finding.incident_type,
                severity=finding.severity,
                status="open",
                measured_value=finding.measured_value,
                detected_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
            db.add(incident)
            db.flush()

            if luminaire.state != "alarm":
                luminaire.state = "alarm"

            wo_info: Optional[tuple[str, WorkOrder]] = None
            if finding.severity in ("critical", "high"):
                group = find_group_work_order_sync(db, luminaire) if settings.work_order_group_by_controller else None
                if group is not None and len(group.incidents) < MAX_WORK_ORDER_INCIDENTS:
                    incident.work_order_id = group.work_order_id
                    if group.status == "in_progress":
                        incident.status = "in_progress"
                    db.flush()
                    db.refresh(group, ["incidents"])
                    wo_info = ("joined", group)
                else:
                    wo = WorkOrder(created_by=None, status="new",
                                   description=f"Автоматично: {finding.description}"[:500])
                    db.add(wo)
                    db.flush()
                    incident.work_order_id = wo.work_order_id
                    wo_info = ("created", wo)

            notify.notify_incident_new(db, incident, auto_wo=wo_info is not None and wo_info[0] == "created",
                                       joined_wo=wo_info[1] if wo_info and wo_info[0] == "joined" else None)
            if wo_info and wo_info[0] == "joined":
                notify.notify_wo_incident_added(db, wo_info[1], incident)
            new_incidents.append(incident)
            logger.info(
                "incident_created",
                incident_id=incident.incident_id,
                luminaire_id=telemetry.luminaire_id,
                type=finding.incident_type,
                severity=finding.severity,
                value=finding.measured_value,
            )

        if new_incidents:
            db.commit()
    except Exception as e:
        db.rollback()
        logger.error("check_thresholds_error", error=str(e))
    finally:
        db.close()

    return new_incidents


def _create_incident_notifications(db: Session, incident: Incident, severity: str):
    notify.notify_incident_new(db, incident)


def resolve_incident_if_recovered(
    luminaire_id: int,
    parameter_name: Optional[str] = None,
    current_value: Optional[float] = None,
    telemetry: Optional[Telemetry] = None,
) -> bool:
    db = next(get_sync_db())
    try:
        thresholds = list(
            db.execute(
                select(Threshold).where(Threshold.parameter_name.in_(["voltage", "current", "power", "temperature"]))
            ).scalars().all()
        )
        cfg = build_fault_config(thresholds)

        open_incidents = db.execute(
            select(Incident).where(
                Incident.luminaire_id == luminaire_id,
                Incident.status.in_(["open", "in_progress"]),
            )
        ).scalars().all()
        if not open_incidents:
            return False

        resolved_any = False
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        if telemetry is not None:
            luminaire = db.query(Luminaire).filter(Luminaire.luminaire_id == luminaire_id).first()
            if luminaire is None:
                return False
            history = _load_history(db, telemetry)[:2]
            info = _luminaire_info(luminaire)
            lost = _lost_phases(db, luminaire, history[0], cfg)
            for inc in open_incidents:
                if inc.incident_type not in AUTO_RESOLVE_TYPES:
                    continue
                if len(history) >= 2 and all(fr.is_resolved(inc.incident_type, smp, info, cfg, lost) for smp in history):
                    resolve_incident_sync(db, inc, "Автоматично: параметри повернулися в норму")
                    notify.notify_auto_resolved(db, inc)
                    resolved_any = True
                    logger.info("incident_auto_resolved", incident_id=inc.incident_id, luminaire_id=luminaire_id, type=inc.incident_type)
        elif parameter_name is not None and current_value is not None:
            thr = next((t for t in thresholds if t.parameter_name == parameter_name), None)
            if thr:
                in_norm = not (
                    (thr.min_value is not None and current_value < float(thr.min_value))
                    or (thr.max_value is not None and current_value > float(thr.max_value))
                )
                related = {
                    "voltage": ("overvoltage", "undervoltage"),
                    "temperature": ("overheating",),
                    "current": ("overcurrent",),
                    "power": ("overpower",),
                }.get(parameter_name, (parameter_name,))
                if in_norm:
                    for inc in open_incidents:
                        if inc.incident_type in related or inc.incident_type == parameter_name:
                            inc.status = "resolved"
                            inc.resolved_at = now
                            resolved_any = True
        else:
            return False

        if not resolved_any:
            return False

        db.flush()
        other_open = db.execute(
            select(Incident.incident_id).where(
                Incident.luminaire_id == luminaire_id,
                Incident.status.in_(OPEN_INCIDENT),
            )
        ).first()
        if not other_open:
            db.query(Luminaire).filter(
                Luminaire.luminaire_id == luminaire_id, Luminaire.state != "no_link"
            ).update({Luminaire.state: "normal"}, synchronize_session=False)

        db.commit()
        return True
    except Exception as e:
        db.rollback()
        logger.error("resolve_incident_error", error=str(e))
        return False
    finally:
        db.close()


def _verdict_judgeable(incident_type: str, smp: Sample, cfg: FaultConfig) -> bool:
    if incident_type == "led_failure":
        return smp.brightness_pct is not None and smp.brightness_pct >= cfg.led_min_brightness_pct and smp.power_w is not None
    if incident_type == "short_circuit":
        return smp.current_a is not None
    if incident_type in ("overvoltage", "undervoltage", "phase_loss"):
        return smp.voltage_v is not None
    if incident_type == "overheating":
        return smp.temperature_c is not None
    if incident_type == "overcurrent":
        return smp.current_a is not None
    if incident_type == "overpower":
        return smp.power_w is not None
    return True


def _describe_sample(smp: Sample) -> str:
    parts = []
    if smp.voltage_v is not None:
        parts.append(f"U={smp.voltage_v:.0f} В")
    if smp.current_a is not None:
        parts.append(f"I={smp.current_a:.2f} А")
    if smp.power_w is not None:
        parts.append(f"P={smp.power_w:.0f} Вт")
    if smp.brightness_pct is not None:
        parts.append(f"яскравість {smp.brightness_pct}%")
    if smp.temperature_c is not None:
        parts.append(f"t={smp.temperature_c:.0f} °C")
    return ", ".join(parts) or "немає даних"


def verify_pending_closures(luminaire_id: int) -> int:
    db = next(get_sync_db())
    changed = 0
    try:
        pending = db.execute(
            select(Incident).where(Incident.luminaire_id == luminaire_id, Incident.status == "verifying")
        ).scalars().all()
        if not pending:
            return 0
        luminaire = db.query(Luminaire).filter(Luminaire.luminaire_id == luminaire_id).first()
        if luminaire is None:
            return 0
        thresholds = list(db.execute(
            select(Threshold).where(Threshold.parameter_name.in_(["voltage", "current", "power", "temperature"]))
        ).scalars().all())
        cfg = build_fault_config(thresholds)
        info = _luminaire_info(luminaire)
        need = settings.incident_verify_samples

        for inc in pending:
            since = inc.closure_requested_at or inc.detected_at
            rows = db.execute(
                select(Telemetry)
                .where(Telemetry.luminaire_id == luminaire_id, Telemetry.measured_at > since)
                .order_by(Telemetry.measured_at.desc())
                .limit(need * 5)
            ).scalars().all()
            samples = [_to_sample(r) for r in rows]
            judged = [smp for smp in samples if _verdict_judgeable(inc.incident_type, smp, cfg)]
            if not judged:
                continue
            lost = _lost_phases(db, luminaire, judged[0], cfg)
            label = FAULT_LABELS_UK.get(inc.incident_type, inc.incident_type)
            if not fr.is_resolved(inc.incident_type, judged[0], info, cfg, lost):
                reason = f"Запит на закриття відхилено: телеметрія досі показує «{label}» ({_describe_sample(judged[0])})"
                wo = reject_closure_sync(db, inc, reason)
                notify.notify_closure(db, inc, "closure_rejected", reason, wo)
                changed += 1
                logger.info("incident_closure_rejected", incident_id=inc.incident_id, luminaire_id=luminaire_id)
                continue
            window = judged[:need]
            if len(window) >= need and all(fr.is_resolved(inc.incident_type, smp, info, cfg, lost) for smp in window):
                note = f"Підтверджено телеметрією: {need} вимір. поспіль у нормі ({_describe_sample(window[0])})"
                wo = resolve_incident_sync(db, inc, note)
                notify.notify_closure(db, inc, "closure_confirmed", note, wo)
                changed += 1
                logger.info("incident_closure_confirmed", incident_id=inc.incident_id, luminaire_id=luminaire_id)

        if changed:
            refresh_luminaire_state_sync(db, luminaire_id)
            db.commit()
    except Exception as e:
        db.rollback()
        logger.error("verify_closures_error", error=str(e), luminaire_id=luminaire_id)
    finally:
        db.close()
    return changed


def expire_pending_closures(now: Optional[datetime] = None) -> int:
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff = now - timedelta(hours=settings.incident_verify_timeout_hours)
    db = next(get_sync_db())
    try:
        stale = db.execute(
            select(Incident).where(Incident.status == "verifying", Incident.closure_requested_at <= cutoff)
        ).scalars().all()
        for inc in stale:
            reason = (
                f"Запит на закриття відхилено: за {settings.incident_verify_timeout_hours:g} год не надійшло "
                f"{settings.incident_verify_samples} вимірювань, що підтверджують усунення несправності"
            )
            wo = reject_closure_sync(db, inc, reason)
            notify.notify_closure(db, inc, "closure_expired", reason, wo)
        if stale:
            db.commit()
        return len(stale)
    except Exception as e:
        db.rollback()
        logger.error("expire_closures_error", error=str(e))
        return 0
    finally:
        db.close()
