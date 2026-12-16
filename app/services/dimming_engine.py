from __future__ import annotations

import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func

from app.core.config import get_settings
from app.db.session import get_sync_db
from app.models.brightness_command import BrightnessCommand
from app.models.controller import Controller
from app.models.dimming_scenario import DimmingScenario, ScenarioRule, ZoneScenario
from app.models.luminaire import Luminaire
from app.models.sensor import Sensor
from app.models.sensor_event import SensorEvent
from app.models.zone import Zone
from app.mqtt.service import mqtt_service

logger = structlog.get_logger(__name__)
settings = get_settings()

TWILIGHT_MIN = 60


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def get_sunrise_sunset(latitude: float, longitude: float, dt: datetime) -> tuple[datetime, datetime]:
    day_of_year = dt.timetuple().tm_yday
    zenith = 90.833

    def _calc(is_sunrise: bool) -> datetime:
        lng_hour = longitude / 15.0
        t = day_of_year + (((6.0 if is_sunrise else 18.0) - lng_hour) / 24.0)
        m = (0.9856 * t) - 3.289
        lon_sun = (m + 1.916 * math.sin(math.radians(m)) + 0.020 * math.sin(math.radians(2 * m)) + 282.634) % 360.0
        ra = math.degrees(math.atan(0.91764 * math.tan(math.radians(lon_sun)))) % 360.0
        ra = (ra + (math.floor(lon_sun / 90.0) * 90.0 - math.floor(ra / 90.0) * 90.0)) / 15.0
        sin_dec = 0.39782 * math.sin(math.radians(lon_sun))
        cos_dec = math.cos(math.asin(sin_dec))
        cos_h = (math.cos(math.radians(zenith)) - sin_dec * math.sin(math.radians(latitude))) / (
            cos_dec * math.cos(math.radians(latitude))
        )
        base_day = datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc)
        if cos_h > 1.0:
            return base_day + timedelta(hours=12)
        if cos_h < -1.0:
            return base_day + (timedelta(hours=0) if is_sunrise else timedelta(hours=23, minutes=59))
        h = (360.0 - math.degrees(math.acos(cos_h))) if is_sunrise else math.degrees(math.acos(cos_h))
        local_mean_time = h / 15.0 + ra - (0.06571 * t) - 6.622
        utc_hours = (local_mean_time - lng_hour) % 24.0
        return base_day + timedelta(hours=utc_hours)

    return _calc(True), _calc(False)


def _match_fixed_time(current_t, start_t, end_t) -> bool:
    if start_t and end_t:
        if start_t <= end_t:
            return start_t <= current_t < end_t
        return current_t >= start_t or current_t < end_t
    if start_t:
        return current_t >= start_t
    if end_t:
        return current_t < end_t
    return True


@dataclass(frozen=True)
class SunState:
    is_dark: bool
    is_twilight: bool
    sunrise: datetime
    sunset: datetime


def sun_state(latitude: float, longitude: float, now: datetime) -> SunState:
    local_date = now.astimezone(ZoneInfo(settings.local_timezone))
    sunrise, sunset = get_sunrise_sunset(latitude, longitude, local_date)
    is_dark = not (sunrise <= now < sunset)
    tw = timedelta(minutes=TWILIGHT_MIN)
    is_twilight = abs(now - sunrise) <= tw or abs(now - sunset) <= tw
    return SunState(is_dark=is_dark, is_twilight=is_twilight, sunrise=sunrise, sunset=sunset)


@dataclass(frozen=True)
class ZonePlan:
    dark_level: Optional[int]
    sun: SunState
    min_pct: int
    safe_pct: int
    reason: str
    use_light_sensor: bool = True
    wave_scenario: Optional[DimmingScenario] = None


DEFAULT_SCENARIO_NAME = "Стандартний"


def active_scenario(db, zone_id: int, on_date) -> Optional[DimmingScenario]:
    zs = (
        db.query(ZoneScenario)
        .join(DimmingScenario, DimmingScenario.scenario_id == ZoneScenario.scenario_id)
        .filter(
            ZoneScenario.zone_id == zone_id,
            DimmingScenario.is_active == True,
            ZoneScenario.valid_from <= on_date,
            (ZoneScenario.valid_to.is_(None) | (ZoneScenario.valid_to >= on_date)),
        )
        .order_by(ZoneScenario.valid_from.desc())
        .first()
    )
    if zs:
        return zs.scenario
    return (
        db.query(DimmingScenario)
        .filter(DimmingScenario.scenario_name == DEFAULT_SCENARIO_NAME, DimmingScenario.is_active == True)
        .first()
    )


def scenario_level(rules: list[ScenarioRule], now: datetime, sun: SunState, tz: ZoneInfo) -> Optional[int]:
    current_t = now.astimezone(tz).time()
    sunrise_l = sun.sunrise.astimezone(tz)
    sunset_l = sun.sunset.astimezone(tz)
    fallback = None
    for rule in sorted(rules, key=lambda r: r.rule_id or 0):
        offset = timedelta(minutes=rule.offset_min or 0)
        if rule.time_basis == "fixed":
            if not rule.start_time and not rule.end_time:
                fallback = rule.brightness_pct
                continue
            if _match_fixed_time(current_t, rule.start_time, rule.end_time):
                return rule.brightness_pct
        elif rule.time_basis == "sunset":
            start = (sunset_l + offset).time()
            end = rule.end_time or sunrise_l.time()
            if _match_fixed_time(current_t, start, end):
                return rule.brightness_pct
        elif rule.time_basis == "sunrise":
            end = (sunrise_l + offset).time()
            start = rule.start_time or sunset_l.time()
            if _match_fixed_time(current_t, start, end):
                return rule.brightness_pct
    return fallback


def expire_zone_modes(db, now: datetime) -> int:
    expired = (
        db.query(Zone)
        .filter(Zone.mode != "normal", Zone.mode_until.isnot(None), Zone.mode_until <= _naive_utc(now))
        .all()
    )
    for z in expired:
        logger.info("zone_mode_expired", zone_id=z.zone_id, mode=z.mode)
        z.mode = "normal"
        z.mode_until = None
    return len(expired)


def evaluate_zone(db, zone: Zone, now: datetime) -> ZonePlan:
    tz = ZoneInfo(settings.local_timezone)
    sun = sun_state(float(zone.latitude), float(zone.longitude), now)
    min_pct = int(zone.min_brightness_pct or 0)
    safe_pct = int(zone.safe_brightness_pct if zone.safe_brightness_pct is not None else 100)
    scenario = active_scenario(db, zone.zone_id, now.astimezone(tz).date())
    wave = scenario if scenario is not None and scenario.wave_enabled else None

    if zone.mode == "curfew":
        return ZonePlan(max(min_pct, settings.curfew_brightness_pct), sun, min_pct, safe_pct, "curfew",
                        use_light_sensor=False)
    if zone.mode == "holiday":
        return ZonePlan(max(min_pct, settings.holiday_brightness_pct), sun, min_pct, safe_pct, "holiday")
    if zone.autonomous_mode:
        return ZonePlan(max(min_pct, safe_pct), sun, min_pct, safe_pct, "safe_mode", use_light_sensor=False)
    if scenario is None:
        return ZonePlan(None, sun, min_pct, safe_pct, "no_scenario")

    rules = (
        db.query(ScenarioRule)
        .filter(ScenarioRule.scenario_id == scenario.scenario_id)
        .order_by(ScenarioRule.rule_id)
        .all()
    )
    level = scenario_level(rules, now, sun, tz)
    if level is None:
        return ZonePlan(max(min_pct, safe_pct), sun, min_pct, safe_pct, "no_rule_safe", wave_scenario=wave)
    return ZonePlan(max(min_pct, int(level)), sun, min_pct, safe_pct, f"scenario:{scenario.scenario_id}",
                    wave_scenario=wave)


def light_adjusted_level(plan: ZonePlan, lux: Optional[float]) -> int:
    level = plan.dark_level
    if level is None:
        return -1
    on_lux, off_lux = settings.light_sensor_on_lux, settings.light_sensor_off_lux
    if plan.reason == "curfew":
        return level
    if not plan.use_light_sensor or lux is None:
        return level if plan.sun.is_dark else 0
    if not plan.sun.is_dark and not plan.sun.is_twilight:
        return level if lux <= on_lux else 0
    if plan.sun.is_dark and not plan.sun.is_twilight:
        return level
    if lux <= on_lux:
        return level
    if lux >= off_lux:
        return 0
    ratio = (lux - on_lux) / (off_lux - on_lux)
    value = int(round(level * (1.0 - ratio)))
    return max(plan.min_pct, value) if value > 0 else 0


def ramp(current: int, target: int, step: int) -> int:
    if step <= 0 or abs(target - current) <= step:
        return target
    return current + step if target > current else current - step


def calculate_brightness_for_zone(zone_id: int, current_time: datetime) -> Optional[int]:
    db = next(get_sync_db())
    try:
        zone = db.query(Zone).filter(Zone.zone_id == zone_id).first()
        if not zone:
            return None
        plan = evaluate_zone(db, zone, current_time)
        lvl = light_adjusted_level(plan, None)
        return None if lvl < 0 else lvl
    finally:
        db.close()


_wave_hold: dict[int, float] = {}
_wave_lock = threading.Lock()
_last_motion: dict[int, tuple[int, float]] = {}


def _held_by_wave(luminaire_id: int) -> bool:
    with _wave_lock:
        return _wave_hold.get(luminaire_id, 0.0) > time.monotonic()


def manual_locked_ids(db, lum_ids: list[int], now: datetime) -> set[int]:
    if not lum_ids:
        return set()
    cutoff = _naive_utc(now - timedelta(minutes=settings.manual_override_minutes))
    return {
        lid
        for (lid,) in db.query(BrightnessCommand.luminaire_id)
        .filter(
            BrightnessCommand.luminaire_id.in_(lum_ids),
            BrightnessCommand.source == "manual",
            BrightnessCommand.status.in_(["pending", "sent", "confirmed"]),
            BrightnessCommand.created_at >= cutoff,
        )
        .distinct()
        .all()
    }


def latest_lux_by_luminaire(db, zone_id: int, now: datetime) -> tuple[dict[int, float], Optional[float]]:
    since = _naive_utc(now - timedelta(minutes=settings.light_sensor_max_age_minutes))
    latest = (
        db.query(SensorEvent.sensor_id, func.max(SensorEvent.recorded_at).label("ts"))
        .join(Sensor, Sensor.sensor_id == SensorEvent.sensor_id)
        .join(Controller, Controller.controller_id == Sensor.controller_id)
        .filter(
            Controller.zone_id == zone_id,
            Sensor.sensor_type == "light",
            Sensor.is_active == True,
            SensorEvent.recorded_at >= since,
        )
        .group_by(SensorEvent.sensor_id)
        .subquery()
    )
    rows = (
        db.query(Sensor.luminaire_id, SensorEvent.reading_value)
        .join(latest, (latest.c.sensor_id == SensorEvent.sensor_id) & (latest.c.ts == SensorEvent.recorded_at))
        .join(Sensor, Sensor.sensor_id == SensorEvent.sensor_id)
        .all()
    )
    by_lum: dict[int, float] = {}
    values: list[float] = []
    for lid, val in rows:
        v = float(val)
        values.append(v)
        if lid is not None:
            by_lum[lid] = v
    zone_avg = sorted(values)[len(values) // 2] if values else None
    return by_lum, zone_avg


def calculate_and_send_schedule_commands(now: Optional[datetime] = None) -> int:
    now = now or _utcnow()
    db = next(get_sync_db())
    to_publish: list[tuple[BrightnessCommand, str, int]] = []
    step = settings.brightness_ramp_step_pct
    deadband = settings.brightness_deadband_pct
    try:
        if expire_zone_modes(db, now):
            db.flush()
        for zone in db.query(Zone).all():
            plan = evaluate_zone(db, zone, now)
            if plan.dark_level is None:
                continue
            rows = (
                db.query(Luminaire, Controller.serial_number)
                .join(Controller, Controller.controller_id == Luminaire.controller_id)
                .filter(Controller.zone_id == zone.zone_id, Luminaire.state.in_(["normal", "alarm"]))
                .all()
            )
            if not rows:
                continue
            locked = manual_locked_ids(db, [l.luminaire_id for l, _ in rows], now)
            lux_by_lum, zone_lux = latest_lux_by_luminaire(db, zone.zone_id, now) if plan.use_light_sensor else ({}, None)

            for lum, serial in rows:
                if lum.luminaire_id in locked or _held_by_wave(lum.luminaire_id):
                    continue
                target = light_adjusted_level(plan, lux_by_lum.get(lum.luminaire_id, zone_lux))
                current = int(lum.current_brightness_pct or 0)
                if target < 0 or target == current:
                    continue
                if abs(target - current) < deadband and target not in (0, 100):
                    continue
                nxt = ramp(current, target, step)
                cmd = BrightnessCommand(
                    luminaire_id=lum.luminaire_id, user_id=None, brightness_pct=nxt,
                    source="schedule", priority=1, status="pending",
                )
                db.add(cmd)
                lum.current_brightness_pct = nxt
                to_publish.append((cmd, serial, lum.position_no))

        if not to_publish:
            db.commit()
            return 0
        db.flush()
        sent_at = _naive_utc(_utcnow())
        for cmd, serial, pos_no in to_publish:
            if mqtt_service.publish_command_fast(cmd, serial, pos_no):
                cmd.status, cmd.executed_at = "sent", sent_at
            else:
                cmd.status = "failed"
        db.commit()
        logger.info("schedule_commands_dispatched", count=len(to_publish))
        return len(to_publish)
    except Exception as e:
        db.rollback()
        logger.exception("schedule_commands_error", error=str(e))
        return 0
    finally:
        db.close()


_wave_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="wave")


def _infer_direction(controller_id: int, position_no: int, explicit: Optional[str]) -> str:
    now = time.monotonic()
    prev = _last_motion.get(controller_id)
    _last_motion[controller_id] = (position_no, now)
    if explicit in ("forward", "backward"):
        return explicit
    if prev and now - prev[1] <= settings.wave_direction_window_sec and prev[0] != position_no:
        return "forward" if position_no > prev[0] else "backward"
    return "both"


def wave_targets(luminaires: list[Luminaire], origin_pos: int, direction: str, n: int) -> list[Luminaire]:
    ordered = sorted(luminaires, key=lambda l: l.position_no)
    ahead = [l for l in ordered if l.position_no > origin_pos][:n]
    behind = list(reversed([l for l in ordered if l.position_no < origin_pos]))[:n]
    origin = [l for l in ordered if l.position_no == origin_pos]
    if direction == "forward":
        return origin + ahead
    if direction == "backward":
        return origin + behind
    out = list(origin)
    for i in range(max(len(ahead), len(behind))):
        out += ahead[i:i + 1] + behind[i:i + 1]
    return out


def run_light_wave(sensor_id: int, direction: Optional[str] = None) -> int:
    db = next(get_sync_db())
    try:
        sensor = db.query(Sensor).filter(Sensor.sensor_id == sensor_id, Sensor.is_active == True).first()
        if not sensor or sensor.sensor_type != "motion":
            return 0
        ctrl = db.query(Controller).filter(Controller.controller_id == sensor.controller_id).first()
        zone = db.query(Zone).filter(Zone.zone_id == ctrl.zone_id).first() if ctrl else None
        if not ctrl or not zone:
            return 0
        now = _utcnow()
        plan = evaluate_zone(db, zone, now)
        scenario = plan.wave_scenario
        if scenario is None or plan.reason in ("curfew", "safe_mode"):
            return 0
        lux_by_lum, zone_lux = latest_lux_by_luminaire(db, zone.zone_id, now)
        if light_adjusted_level(plan, zone_lux) <= 0:
            return 0

        lums = (
            db.query(Luminaire)
            .filter(Luminaire.controller_id == ctrl.controller_id, Luminaire.state.in_(["normal", "alarm"]))
            .all()
        )
        if not lums:
            return 0
        origin = next((l for l in lums if l.luminaire_id == sensor.luminaire_id), None) or min(
            lums, key=lambda l: l.position_no
        )
        way = _infer_direction(ctrl.controller_id, origin.position_no, direction)
        n = max(1, min(10, int(scenario.wave_luminaires_count or settings.wave_default_count)))
        targets = wave_targets(lums, origin.position_no, way, n)
        locked = manual_locked_ids(db, [l.luminaire_id for l in targets], now)
        level = max(plan.min_pct, int(scenario.wave_boost_pct if scenario.wave_boost_pct is not None else 100))
        duration = int(scenario.wave_duration_sec or 30)

        hold_until = time.monotonic() + duration
        affected: list[int] = []
        for i, lum in enumerate(targets):
            if lum.luminaire_id in locked:
                continue
            with _wave_lock:
                _wave_hold[lum.luminaire_id] = max(_wave_hold.get(lum.luminaire_id, 0.0), hold_until)
            affected.append(lum.luminaire_id)
            if int(lum.current_brightness_pct or 0) >= level:
                continue
            cmd = BrightnessCommand(luminaire_id=lum.luminaire_id, user_id=None, brightness_pct=level,
                                    source="wave", priority=2, status="pending")
            db.add(cmd)
            db.flush()
            if mqtt_service.publish_command_fast(cmd, ctrl.serial_number, lum.position_no):
                cmd.status, cmd.executed_at = "sent", _naive_utc(_utcnow())
                lum.current_brightness_pct = level
            else:
                cmd.status = "failed"
            db.commit()
            if i < len(targets) - 1:
                time.sleep(settings.wave_step_delay_ms / 1000.0)
        if affected:
            threading.Timer(duration + 0.5, _restore_after_wave_safe, args=(affected,)).start()
            logger.info("light_wave_triggered", sensor_id=sensor_id, origin=origin.luminaire_id,
                        direction=way, count=len(affected), level=level)
        return len(affected)
    except Exception as e:
        db.rollback()
        logger.exception("light_wave_error", error=str(e))
        return 0
    finally:
        db.close()


def restore_after_wave(luminaire_ids: list[int]) -> int:
    now_m = time.monotonic()
    with _wave_lock:
        due = [lid for lid in luminaire_ids if _wave_hold.get(lid, 0.0) <= now_m]
        for lid in due:
            _wave_hold.pop(lid, None)
    if not due:
        return 0
    now = _utcnow()
    db = next(get_sync_db())
    sent = 0
    try:
        rows = (
            db.query(Luminaire, Controller.serial_number, Controller.zone_id)
            .join(Controller, Controller.controller_id == Luminaire.controller_id)
            .filter(Luminaire.luminaire_id.in_(due), Luminaire.state.in_(["normal", "alarm"]))
            .all()
        )
        locked = manual_locked_ids(db, due, now)
        plans: dict[int, tuple[ZonePlan, dict, Optional[float]]] = {}
        for lum, serial, zone_id in rows:
            if lum.luminaire_id in locked:
                continue
            if zone_id not in plans:
                zone = db.query(Zone).filter(Zone.zone_id == zone_id).first()
                plan = evaluate_zone(db, zone, now)
                plans[zone_id] = (plan, *latest_lux_by_luminaire(db, zone_id, now))
            plan, by_lum, zone_lux = plans[zone_id]
            base = light_adjusted_level(plan, by_lum.get(lum.luminaire_id, zone_lux))
            if base < 0 or base == lum.current_brightness_pct:
                continue
            cmd = BrightnessCommand(luminaire_id=lum.luminaire_id, user_id=None, brightness_pct=base,
                                    source="schedule", priority=1, status="pending")
            db.add(cmd)
            db.flush()
            if mqtt_service.publish_command_fast(cmd, serial, lum.position_no):
                cmd.status, cmd.executed_at = "sent", _naive_utc(_utcnow())
                lum.current_brightness_pct = base
                sent += 1
            else:
                cmd.status = "failed"
        db.commit()
        return sent
    except Exception as e:
        db.rollback()
        logger.exception("wave_restore_error", error=str(e))
        return 0
    finally:
        db.close()


def _restore_after_wave_safe(ids: list[int]) -> None:
    restore_after_wave(ids)


def submit_motion(sensor_id: int, direction: Optional[str] = None) -> None:
    _wave_executor.submit(run_light_wave, sensor_id, direction)
