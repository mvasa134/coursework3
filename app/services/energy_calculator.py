from datetime import date, datetime, time, timezone, timedelta
from typing import Optional
import structlog

from app.core.config import get_settings
from app.db.session import get_sync_db
from app.models.energy_saving import EnergySaving
from app.models.luminaire import Luminaire
from app.models.controller import Controller
from app.models.telemetry import Telemetry
from sqlalchemy import func, text

logger = structlog.get_logger(__name__)
settings = get_settings()


DEFAULT_STEP_SEC = 60
MAX_GAP_SEC = 600

_ENERGY_SQL = text("""
SELECT d.luminaire_id,
       SUM(CASE WHEN d.power_w > 0 THEN d.power_w * d.dt ELSE 0 END) / 3600.0 AS wh,
       SUM(CASE WHEN d.power_w > 0 THEN d.dt ELSE 0 END)                       AS on_sec
FROM (
    SELECT n.luminaire_id, n.power_w,
           CASE
             WHEN n.next_at IS NULL THEN CAST(:default_step AS FLOAT)
             WHEN DATEDIFF(SECOND, n.measured_at, n.next_at) > :max_gap THEN CAST(:max_gap AS FLOAT)
             ELSE DATEDIFF(MILLISECOND, n.measured_at, n.next_at) / 1000.0
           END AS dt
    FROM (
        SELECT luminaire_id, CAST(power_w AS FLOAT) AS power_w, measured_at,
               LEAD(measured_at) OVER (PARTITION BY luminaire_id ORDER BY measured_at) AS next_at
        FROM dbo.Telemetry
        WHERE measured_at >= :day_start AND measured_at < :day_end
    ) n
) d
GROUP BY d.luminaire_id
""")



def _per_luminaire_energy(db, target_date: date) -> dict[int, tuple[float, float]]:
    day_start = datetime.combine(target_date, time.min)
    rows = db.execute(
        _ENERGY_SQL,
        {"day_start": day_start, "day_end": day_start + timedelta(days=1),
         "default_step": DEFAULT_STEP_SEC, "max_gap": MAX_GAP_SEC},
    ).all()
    return {int(lid): (float(wh or 0.0), float(on_sec or 0.0)) for lid, wh, on_sec in rows}


def compute_zone_energy(
    rated_power_by_lum: dict[int, float], energy_by_lum: dict[int, tuple[float, float]]
) -> tuple[float, float]:
    actual_wh = 0.0
    baseline_wh = 0.0
    for lid, rated in rated_power_by_lum.items():
        wh, on_sec = energy_by_lum.get(lid, (0.0, 0.0))
        actual_wh += wh
        baseline_wh += rated * on_sec / 3600.0
    return actual_wh / 1000.0, baseline_wh / 1000.0


def savings_percent(actual_kwh: float, baseline_kwh: float) -> float:
    """Економія = (E_база − E_факт) / E_база × 100 %."""
    return (baseline_kwh - actual_kwh) / baseline_kwh * 100.0 if baseline_kwh > 0 else 0.0


def calculate_daily_energy_savings(target_date: Optional[date] = None):
    if target_date is None:
        target_date = (datetime.now(timezone.utc) - timedelta(days=1)).date()

    db = next(get_sync_db())
    try:
        energy = _per_luminaire_energy(db, target_date)
        rated_rows = (
            db.query(Controller.zone_id, Luminaire.luminaire_id, Luminaire.rated_power_w)
            .join(Controller, Controller.controller_id == Luminaire.controller_id)
            .all()
        )
        by_zone: dict[int, dict[int, float]] = {}
        for zone_id, lid, rated in rated_rows:
            by_zone.setdefault(zone_id, {})[lid] = float(rated)

        for zone_id, rated_by_lum in by_zone.items():
            actual_kwh, baseline_kwh = compute_zone_energy(rated_by_lum, energy)
            if baseline_kwh == 0 and actual_kwh == 0:
                continue
            baseline_kwh = max(baseline_kwh, actual_kwh)
            savings_kwh = baseline_kwh - actual_kwh
            co2_saved_kg = savings_kwh * settings.co2_emission_factor_kg_per_kwh

            existing = db.query(EnergySaving).filter(
                EnergySaving.zone_id == zone_id, EnergySaving.period_date == target_date
            ).first()
            if existing:
                existing.actual_kwh = round(actual_kwh, 3)
                existing.baseline_kwh = round(baseline_kwh, 3)
                existing.co2_saved_kg = round(co2_saved_kg, 3)
            else:
                db.add(EnergySaving(
                    zone_id=zone_id, period_date=target_date, actual_kwh=round(actual_kwh, 3),
                    baseline_kwh=round(baseline_kwh, 3), co2_saved_kg=round(co2_saved_kg, 3),
                ))
            logger.info(
                "daily_energy_calculated", zone_id=zone_id, date=target_date.isoformat(),
                actual_kwh=round(actual_kwh, 3), baseline_kwh=round(baseline_kwh, 3),
                savings_pct=round(savings_percent(actual_kwh, baseline_kwh), 1),
            )
        db.commit()
    except Exception as e:
        db.rollback()
        logger.error("energy_calculation_error", date=target_date.isoformat() if target_date else None, error=str(e))
    finally:
        db.close()


def calculate_energy_savings_for_period(
    zone_id: int,
    from_date: date,
    to_date: date,
) -> dict:
    db = next(get_sync_db())
    try:
        result = db.query(
            func.sum(EnergySaving.actual_kwh).label("total_actual"),
            func.sum(EnergySaving.baseline_kwh).label("total_baseline"),
            func.sum(EnergySaving.co2_saved_kg).label("total_co2"),
            func.sum(EnergySaving.savings_kwh).label("total_savings"),
            func.count(EnergySaving.saving_id).label("days"),
        ).filter(
            EnergySaving.zone_id == zone_id,
            EnergySaving.period_date >= from_date,
            EnergySaving.period_date <= to_date,
        ).first()

        total_actual = float(result.total_actual) if result.total_actual else 0
        total_baseline = float(result.total_baseline) if result.total_baseline else 0
        total_savings = float(result.total_savings) if result.total_savings else 0
        total_co2 = float(result.total_co2) if result.total_co2 else 0
        days = result.days or 0

        savings_pct = (total_savings / total_baseline * 100) if total_baseline > 0 else 0

        return {
            "zone_id": zone_id,
            "period_from": from_date,
            "period_to": to_date,
            "total_actual_kwh": round(total_actual, 3),
            "total_baseline_kwh": round(total_baseline, 3),
            "total_savings_kwh": round(total_savings, 3),
            "total_co2_saved_kg": round(total_co2, 3),
            "savings_percent": round(savings_pct, 1),
            "days_count": days,
        }

    finally:
        db.close()