import asyncio
from datetime import datetime, timezone
import inspect

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
import structlog

from app.core.config import get_settings
from app.mqtt.service import mqtt_service
from app.services.data_retention import cleanup_old_data
from app.services.dimming_engine import calculate_and_send_schedule_commands
from app.services.energy_calculator import calculate_daily_energy_savings
from app.services.notifications import process_notification_queue

logger = structlog.get_logger(__name__)
settings = get_settings()

scheduler = AsyncIOScheduler(timezone="UTC")


async def _run_sync_or_async(fn, *args):
    if inspect.iscoroutinefunction(fn):
        return await fn(*args)
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fn, *args)


async def _run_notifications_job():
    await _run_sync_or_async(process_notification_queue)


async def _run_schedule_commands_job():
    await _run_sync_or_async(calculate_and_send_schedule_commands)


async def _run_daily_energy_job():
    await _run_sync_or_async(calculate_daily_energy_savings)


async def _run_today_energy_job():
    today = datetime.now(timezone.utc).date()
    await _run_sync_or_async(calculate_daily_energy_savings, today)


async def _run_stale_controllers_job():
    await _run_sync_or_async(mqtt_service.check_stale_controllers)


async def _run_expire_closures_job():
    from app.services.diagnostics import expire_pending_closures
    n = await _run_sync_or_async(expire_pending_closures)
    if n:
        logger.info("incident_closures_expired", count=n)


async def _run_health_ping_job():
    await _run_sync_or_async(mqtt_service.send_health_pings)


async def _run_health_evaluate_job():
    await _run_sync_or_async(mqtt_service.evaluate_health)


async def _run_data_retention_job():
    await _run_sync_or_async(cleanup_old_data)


def _daily_backup():
    import importlib.util
    import os

    path = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "db_backup.py")
    spec = importlib.util.spec_from_file_location("db_backup", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        mod.run_full_backup()
        mod.cleanup_old_backups()
    except Exception as e:
        logger.error("daily_backup_failed", error=str(e))


async def _run_backup_job():
    await _run_sync_or_async(_daily_backup)


def start_scheduler():
    if scheduler.running:
        return

    scheduler.add_job(
        _run_notifications_job,
        IntervalTrigger(seconds=10),
        id="process_notifications",
        name="Обробка черги сповіщень",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _run_stale_controllers_job,
        IntervalTrigger(seconds=60),
        id="check_stale_controllers",
        name="Перевірка втрати зв'язку з контролерами",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _run_health_ping_job,
        IntervalTrigger(seconds=max(15, settings.mqtt_ping_interval_sec)),
        id="mqtt_health_ping",
        name="Health-ping контролерів (MQTT)",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _run_health_evaluate_job,
        IntervalTrigger(seconds=15),
        id="mqtt_health_evaluate",
        name="Оцінка відповідей на health-ping",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _run_today_energy_job,
        IntervalTrigger(minutes=2),
        id="today_energy_savings",
        name="Оновлення споживання енергії за поточну добу",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _run_daily_energy_job,
        CronTrigger(hour=1, minute=0),
        id="daily_energy_savings",
        name="Щоденний розрахунок економії енергії",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _run_schedule_commands_job,
        IntervalTrigger(seconds=60),
        id="schedule_commands",
        name="Розрахунок команд за розкладом",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _run_expire_closures_job,
        IntervalTrigger(minutes=10),
        id="expire_incident_closures",
        name="Відхилення непідтверджених запитів на закриття аварій",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _run_data_retention_job,
        CronTrigger(hour=2, minute=0),
        id="data_retention",
        name="Очищення старої телеметрії (понад 12 міс.)",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    if settings.backup_enabled:
        scheduler.add_job(
            _run_backup_job,
            CronTrigger(hour=settings.backup_hour_utc, minute=30),
            id="daily_backup",
            name="Щоденне резервне копіювання БД",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    scheduler.start()
    logger.info("scheduler_started", jobs=[job.id for job in scheduler.get_jobs()])


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("scheduler_stopped")