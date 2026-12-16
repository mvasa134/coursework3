from datetime import datetime, timedelta

import structlog
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import get_sync_db

logger = structlog.get_logger(__name__)

BATCH_SIZE = 10_000

_TABLES = {"Telemetry": "measured_at", "SensorEvents": "recorded_at"}


def _purge(db, table: str, cutoff: datetime) -> int:
    if table not in _TABLES:
        raise ValueError(f"Очищення не дозволене для {table}")
    total = 0
    while True:
        deleted = db.execute(
            text("EXEC dbo.usp_PurgeTimeSeries @table = :t, @before = :cutoff, @batch = :n"),
            {"t": table, "n": BATCH_SIZE, "cutoff": cutoff},
        ).scalar() or 0
        db.commit()
        total += deleted
        if deleted < BATCH_SIZE:
            return total


def cleanup_old_data() -> int:
    settings = get_settings()
    db = next(get_sync_db())
    try:
        now = datetime.utcnow()
        tel_cutoff = now - timedelta(days=30 * settings.telemetry_retention_months)
        ev_cutoff = now - timedelta(days=settings.sensor_events_retention_days)
        tel = _purge(db, "Telemetry", tel_cutoff)
        ev = _purge(db, "SensorEvents", ev_cutoff)
        logger.info("data_retention_cleanup", deleted_telemetry=tel, deleted_sensor_events=ev,
                    telemetry_cutoff=tel_cutoff.isoformat(), sensor_events_cutoff=ev_cutoff.isoformat())
        return tel + ev
    except Exception as e:
        db.rollback()
        logger.error("data_retention_error", error=str(e))
        raise
    finally:
        db.close()
