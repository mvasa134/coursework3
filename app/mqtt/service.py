import asyncio
import json
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Awaitable, Callable, Optional
from sqlalchemy import update
import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from pydantic import ValidationError
import structlog

from app.core.config import get_settings
from app.db.session import get_sync_db
from app.models.brightness_command import BrightnessCommand
from app.models.controller import Controller
from app.models.incident import Incident
from app.models.luminaire import Luminaire
from app.models.registration import DeviceRegistration
from app.models.sensor import Sensor
from app.models.sensor_event import SensorEvent
from app.models.telemetry import Telemetry
from app.models.work_order import WorkOrder
from app.models.zone import Zone
from app.schemas.telemetry import TelemetryCreate
from app.services import notify
from app.services.incident_flow import OPEN_INCIDENT, resolve_incident_sync
from app.services.diagnostics import (
    check_telemetry_thresholds,
    resolve_incident_if_recovered,
    verify_pending_closures,
)

logger = structlog.get_logger(__name__)
settings = get_settings()


def _mark_controller_down(db, ctrl: Controller) -> int:
    changed = 0
    ctrl.status = "offline"
    for lum in ctrl.luminaires:
        if lum.state == "normal":
            lum.state = "no_link"
            changed += 1
    return changed


def escalate_prolonged_no_link(db, now: Optional[datetime] = None) -> int:
    """Створити аварії no_link для контролерів, що не виходили на зв'язок довше за поріг (за замовчуванням 12 год).

    Відлік — від last_seen_at (останнє повідомлення контролера). Контролери без жодного повідомлення (last_seen_at IS NULL)
    пропускаються: невідомо, відколи зв'язку немає. Критичність «Середня», наряд автоматично не створюється (FR-4.2),
    measured_value = кількість годин без зв'язку. Повертає кількість нових аварій; commit робить викликач.
    """
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff = now - timedelta(hours=settings.no_link_incident_after_hours)
    ctrls = (
        db.query(Controller)
        .filter(
            Controller.status == "offline",
            Controller.last_seen_at.isnot(None),
            Controller.last_seen_at <= cutoff,
        )
        .all()
    )
    created = 0
    for ctrl in ctrls:
        hours_down = round((now - ctrl.last_seen_at).total_seconds() / 3600.0, 1)
        new_for_ctrl: list[Incident] = []
        for lum in ctrl.luminaires:
            existing = (
                db.query(Incident.incident_id)
                .filter(
                    Incident.luminaire_id == lum.luminaire_id,
                    Incident.incident_type == "no_link",
                    Incident.status.in_(OPEN_INCIDENT),
                )
                .first()
            )
            if existing:
                continue
            inc = Incident(
                luminaire_id=lum.luminaire_id,
                incident_type="no_link",
                severity="medium",
                status="open",
                measured_value=hours_down,
                detected_at=now,
            )
            db.add(inc)
            db.flush()
            new_for_ctrl.append(inc)
            created += 1
        notify.notify_link_lost(db, ctrl, new_for_ctrl, hours_down)
    return created


def _mark_controller_up(db, ctrl: Controller) -> int:
    """Зв'язок відновився: online, закрити аварії no_link, світильники no_link → normal (або alarm, якщо є інші аварії)."""
    ctrl.status = "online"
    ctrl.last_seen_at = datetime.utcnow()
    resolved = 0
    closed: list[Incident] = []
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for lum in ctrl.luminaires:
        for inc in (
            db.query(Incident)
            .filter(
                Incident.luminaire_id == lum.luminaire_id,
                Incident.incident_type == "no_link",
                Incident.status.in_(OPEN_INCIDENT),
            )
            .all()
        ):
            resolve_incident_sync(db, inc, "Зв'язок з контролером відновлено")
            closed.append(inc)
            resolved += 1
        if lum.state == "no_link":
            db.flush()
            other = (
                db.query(Incident.incident_id)
                .filter(
                    Incident.luminaire_id == lum.luminaire_id,
                    Incident.status.in_(OPEN_INCIDENT),
                )
                .first()
            )
            lum.state = "alarm" if other else "normal"
    notify.notify_link_restored(db, ctrl, closed)
    return resolved


class MQTTService:
    """Сервіс для роботи з MQTT брокером."""

    def __init__(self):
        self.client: Optional[mqtt.Client] = None
        self.connected = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._unknown_devices: set[tuple[str, int]] = set()
        self._telemetry_handler: Optional[Callable[[dict], Awaitable[None]]] = None
        self._status_handler: Optional[Callable[[dict], Awaitable[None]]] = None
        self._now: Callable[[], float] = time.monotonic
        self._last_heard: dict[str, float] = {}
        self._pending_ping: dict[str, float] = {}
        self._link_state: dict[str, bool] = {}
        n = max(1, settings.mqtt_workers)
        self._workers = [ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"mqtt-w{i}") for i in range(n)]

    def set_telemetry_handler(self, handler: Callable[[dict], Awaitable[None]]):
        self._telemetry_handler = handler

    def set_status_handler(self, handler: Callable[[dict], Awaitable[None]]):
        self._status_handler = handler

    def connect(self) -> bool:
        """Підключення до MQTT брокера."""
        try:
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                self._loop = None

            self.client = mqtt.Client(
                callback_api_version=CallbackAPIVersion.VERSION2,
                client_id=settings.mqtt_client_id,
                clean_session=True,
            )

            if settings.mqtt_username and settings.mqtt_password:
                self.client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

            if settings.mqtt_tls_enabled:
                self.client.tls_set(
                    ca_certs=settings.mqtt_tls_ca_certs,
                    certfile=settings.mqtt_tls_certfile,
                    keyfile=settings.mqtt_tls_keyfile,
                )

            self.client.on_connect = self._on_connect
            self.client.on_disconnect = self._on_disconnect
            self.client.on_message = self._on_message

            self.client.connect(
                settings.mqtt_broker_host,
                settings.mqtt_broker_port,
                keepalive=60,
            )
            self.client.loop_start()
            return True

        except Exception as e:
            logger.error("mqtt_connect_failed", error=str(e))
            return False

    def disconnect(self):
        """Відключення від брокера."""
        if self.client:
            self.client.loop_stop()
            self.client.disconnect()
            self.connected = False

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            self.connected = True
            logger.info("mqtt_connected", host=settings.mqtt_broker_host)

            client.subscribe(settings.mqtt_topic_telemetry, qos=1)
            client.subscribe(settings.mqtt_topic_status, qos=1)
            client.subscribe("lighting/+/sensor", qos=1)
            client.subscribe("lighting/+/ack", qos=1)
            client.subscribe("lighting/+/pong", qos=1)
            self._pending_ping.clear()
            if settings.mqtt_auto_register:
                client.subscribe(settings.mqtt_topic_register, qos=1)
        else:
            logger.error("mqtt_connect_failed", reason_code=reason_code)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected = False
        logger.warning("mqtt_disconnected", reason_code=reason_code)

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode())
            parts = msg.topic.split("/")
            if len(parts) != 3:
                return
            device_id, kind = parts[1], parts[2]
        except Exception as e:
            logger.error("mqtt_message_error", topic=msg.topic, error=str(e))
            return
        if kind in ("telemetry", "sensor", "ack", "pong", "status"):
            self._last_heard[device_id] = self._now()
        worker = self._workers[zlib.crc32(device_id.encode()) % len(self._workers)]
        try:
            worker.submit(self._process_message, device_id, kind, payload, msg.topic)
        except RuntimeError:
            pass

    def _process_message(self, device_id: str, kind: str, payload: dict, topic: str) -> None:
        try:
            if kind in ("telemetry", "sensor", "ack", "pong") or (
                kind == "status" and payload.get("status") != "offline"
            ):
                self._heard(device_id, refresh_last_seen=(kind == "pong"))

            if kind == "telemetry":
                self._save_telemetry(device_id, payload)
            elif kind == "register" and settings.mqtt_auto_register:
                self._register_device(device_id, payload)
            elif kind == "status":
                self._handle_device_status(device_id, payload)
            elif kind == "sensor":
                self._handle_sensor_message(device_id, payload)
            elif kind == "ack":
                self._handle_command_ack(payload)
        except Exception as e:
            logger.error("mqtt_message_error", topic=topic, error=str(e))

    def _register_device(self, device_id: str, payload: dict) -> None:
        try:
            reg = DeviceRegistration(**payload)
        except ValidationError as e:
            logger.warning("register_invalid", device_id=device_id, error=str(e))
            return

        if reg.serial_number != device_id:
            logger.warning("register_serial_mismatch", topic=device_id, payload=reg.serial_number)
            return

        db = next(get_sync_db())
        try:
            zone = db.query(Zone).filter(Zone.zone_name == reg.zone).first()
            if not zone:
                first_lum = reg.luminaires[0] if reg.luminaires else None
                lat = getattr(reg, "latitude", None)
                lon = getattr(reg, "longitude", None)

                zone = Zone(
                    zone_name=reg.zone,
                    latitude=lat if lat is not None else (first_lum.latitude if first_lum else 0.0),
                    longitude=lon if lon is not None else (first_lum.longitude if first_lum else 0.0),
                )
                db.add(zone)
                db.flush()

            controller = db.query(Controller).filter(
                Controller.serial_number == reg.serial_number
            ).first()
            is_new = controller is None
            if is_new:
                controller = Controller(
                    zone_id=zone.zone_id,
                    serial_number=reg.serial_number,
                    is_simulator=True,
                    installed_at=date.today(),
                )
                db.add(controller)

            controller.firmware_version = reg.firmware_version
            controller.ip_address = reg.ip_address
            controller.status = "online"
            db.execute(
                update(Controller)
                .where(Controller.controller_id == controller.controller_id)
                .values(last_seen_at=datetime.utcnow(), status="online")
            )
            db.flush()

            existing = {
                p for (p,) in db.query(Luminaire.position_no)
                .filter(Luminaire.controller_id == controller.controller_id)
            }
            created = 0
            for l in reg.luminaires:
                if l.position_no in existing:
                    continue
                db.add(Luminaire(
                    controller_id=controller.controller_id,
                    position_no=l.position_no,
                    phase=((l.position_no - 1) % 3) + 1,
                    latitude=l.latitude,
                    longitude=l.longitude,
                    rated_power_w=l.rated_power_w,
                    current_brightness_pct=70,
                ))
                created += 1

            sensors_created = 0
            if reg.sensors:
                db.flush()
                lum_by_pos = {
                    pos: lid for lid, pos in db.query(Luminaire.luminaire_id, Luminaire.position_no)
                    .filter(Luminaire.controller_id == controller.controller_id)
                }
                have = {
                    (lid, st) for lid, st in db.query(Sensor.luminaire_id, Sensor.sensor_type)
                    .filter(Sensor.controller_id == controller.controller_id)
                }
                for sr in reg.sensors:
                    lid = lum_by_pos.get(sr.position_no)
                    if lid is None or (lid, sr.sensor_type) in have:
                        continue
                    db.add(Sensor(controller_id=controller.controller_id, luminaire_id=lid,
                                  sensor_type=sr.sensor_type, is_active=True, installed_at=date.today()))
                    have.add((lid, sr.sensor_type))
                    sensors_created += 1

            self._unknown_devices = {k for k in self._unknown_devices if k[0] != device_id}

            db.commit()
            logger.info("device_registered", serial=reg.serial_number, new_controller=is_new, new_luminaires=created,
                        new_sensors=sensors_created)
        except Exception as e:
            db.rollback()
            logger.error("register_failed", device_id=device_id, error=str(e))
        finally:
            db.close()

    def _save_telemetry(self, device_id: str, payload: dict) -> None:
        position_no = payload.get("position_no")
        if position_no is None:
            logger.warning("telemetry_no_position", device_id=device_id)
            return

        db = next(get_sync_db())
        record: Optional[Telemetry] = None
        was_alarm = False
        try:
            luminaire = (
                db.query(Luminaire)
                .join(Controller, Controller.controller_id == Luminaire.controller_id)
                .filter(
                    Controller.serial_number == device_id,
                    Luminaire.position_no == position_no,
                )
                .first()
            )
            if not luminaire:
                key = (device_id, position_no)
                if key not in self._unknown_devices:
                    self._unknown_devices.add(key)
                    logger.warning("telemetry_unknown_device", device_id=device_id, position_no=position_no)
                    if settings.mqtt_auto_register and self.client:
                        self.client.publish(f"lighting/{device_id}/register_request", "{}", qos=1)
                return

            try:
                data = TelemetryCreate(**{**payload, "luminaire_id": luminaire.luminaire_id})
            except ValidationError as e:
                logger.warning("telemetry_invalid", device_id=device_id, error=str(e))
                return

            record = Telemetry(
                luminaire_id=luminaire.luminaire_id,
                voltage_v=data.voltage_v,
                current_a=data.current_a,
                power_w=data.power_w,
                brightness_pct=data.brightness_pct,
                temperature_c=data.temperature_c,
                cos_phi=data.cos_phi,
                measured_at=datetime.utcnow(),
            )
            db.add(record)

            luminaire.current_brightness_pct = data.brightness_pct
            if luminaire.state == "no_link":
                has_open = (
                    db.query(Incident.incident_id)
                    .filter(Incident.luminaire_id == luminaire.luminaire_id,
                            Incident.status.in_(OPEN_INCIDENT),
                            Incident.incident_type != "no_link")
                    .first()
                )
                luminaire.state = "alarm" if has_open else "normal"
            was_alarm = luminaire.state == "alarm"

            controller = luminaire.controller
            db.execute(
                update(Controller)
                .where(Controller.controller_id == luminaire.controller_id)
                .values(last_seen_at=datetime.utcnow(), status="online")
            )
            controller.status = "online"

            db.commit()
            db.refresh(record)
        except Exception as e:
            db.rollback()
            logger.error("telemetry_save_failed", device_id=device_id, error=str(e))
            return
        finally:
            db.close()

        if record is not None:
            check_telemetry_thresholds(record)
            if was_alarm:
                verify_pending_closures(record.luminaire_id)
                resolve_incident_if_recovered(record.luminaire_id, telemetry=record)

    def _handle_device_status(self, device_id: str, payload: dict) -> None:
        status_val = payload.get("status")
        if status_val not in ("online", "offline"):
            return

        db = next(get_sync_db())
        try:
            controller = db.query(Controller).filter(Controller.serial_number == device_id).first()
            if not controller:
                return

            controller.status = status_val
            if status_val == "online":
                controller.last_seen_at = datetime.utcnow()
                for lum in controller.luminaires:
                    if lum.state == "no_link":
                        lum.state = "normal"
            else:
                for lum in controller.luminaires:
                    if lum.state == "normal":
                        lum.state = "no_link"

            db.commit()
            logger.info("controller_status_updated", device_id=device_id, status=status_val)
        except Exception as e:
            db.rollback()
            logger.error("status_update_failed", device_id=device_id, error=str(e))
        finally:
            db.close()

    def _handle_sensor_message(self, device_id: str, payload: dict) -> None:
        """Обробка події датчика руху/освітленості з MQTT (lighting/{serial}/sensor)."""
        sensor_type = payload.get("sensor_type", "motion")
        if sensor_type not in ("motion", "light"):
            logger.warning("sensor_invalid_type", device_id=device_id, sensor_type=sensor_type)
            return
        position_no = payload.get("position_no")
        try:
            reading_value = float(payload.get("reading_value", 1.0))
        except (TypeError, ValueError):
            logger.warning("sensor_invalid_value", device_id=device_id)
            return
        if not (0.0 <= reading_value <= 200000.0):
            logger.warning("sensor_value_out_of_range", device_id=device_id, value=reading_value)
            return

        db = next(get_sync_db())
        motion_sensor_id: Optional[int] = None
        try:
            controller = db.query(Controller).filter(Controller.serial_number == device_id).first()
            if not controller:
                return

            luminaire_id = None
            if position_no is not None:
                luminaire_id = (
                    db.query(Luminaire.luminaire_id)
                    .filter(
                        Luminaire.controller_id == controller.controller_id,
                        Luminaire.position_no == position_no,
                    )
                    .scalar()
                )

            sensor = (
                db.query(Sensor)
                .filter(
                    Sensor.controller_id == controller.controller_id,
                    Sensor.sensor_type == sensor_type,
                    (Sensor.luminaire_id == luminaire_id) if luminaire_id is not None else Sensor.luminaire_id.is_(None),
                )
                .first()
            )
            if not sensor:
                sensor = Sensor(
                    controller_id=controller.controller_id,
                    luminaire_id=luminaire_id,
                    sensor_type=sensor_type,
                    is_active=True,
                )
                db.add(sensor)
                db.flush()

            db.add(
                SensorEvent(
                    sensor_id=sensor.sensor_id,
                    reading_value=reading_value,
                    recorded_at=datetime.utcnow(),
                )
            )
            db.commit()

            if sensor_type == "motion" and reading_value >= 1.0 and sensor.is_active:
                motion_sensor_id = sensor.sensor_id
        except Exception as e:
            db.rollback()
            logger.error("sensor_message_error", device_id=device_id, error=str(e))
        finally:
            db.close()

        if motion_sensor_id is not None:
            from app.services.dimming_engine import submit_motion

            direction = payload.get("direction")
            submit_motion(motion_sensor_id, direction if direction in ("forward", "backward") else None)

    def _handle_command_ack(self, payload: dict) -> None:
        command_id = payload.get("command_id")
        if not command_id:
            return
        db = next(get_sync_db())
        try:
            cmd = db.query(BrightnessCommand).filter(BrightnessCommand.command_id == int(command_id)).first()
            status_val = payload.get("status", "confirmed")
            if status_val not in ("confirmed", "failed"):
                status_val = "confirmed"
            if cmd and cmd.status != status_val:
                cmd.status = status_val
                cmd.executed_at = datetime.utcnow()
                if status_val == "confirmed":
                    db.query(Luminaire).filter(Luminaire.luminaire_id == cmd.luminaire_id).update(
                        {Luminaire.current_brightness_pct: cmd.brightness_pct}, synchronize_session=False
                    )
                db.commit()
        except Exception as e:
            db.rollback()
            logger.error("command_ack_error", error=str(e))
        finally:
            db.close()

    def _heard(self, device_id: str, refresh_last_seen: bool = False) -> None:
        """Зафіксувати, що контролер щось надіслав; при переході «не було зв'язку → є» оновити БД."""
        self._last_heard[device_id] = self._now()
        if self._link_state.get(device_id) is True and not refresh_last_seen:
            return
        db = next(get_sync_db())
        try:
            ctrl = db.query(Controller).filter(Controller.serial_number == device_id).first()
            if ctrl is None:
                return
            was_up = self._link_state.get(device_id) is True
            if not was_up:
                resolved = _mark_controller_up(db, ctrl)
                logger.info("controller_link_up", device_id=device_id, resolved_incidents=resolved)
            else:
                ctrl.last_seen_at = datetime.utcnow()
            db.commit()
            self._link_state[device_id] = True
        except Exception as e:
            db.rollback()
            logger.error("controller_link_up_failed", device_id=device_id, error=str(e))
        finally:
            db.close()

    def publish_command_fast(self, command: BrightnessCommand, serial_number: str, position_no: int) -> bool:
        """Швидка неблокуюча публікація команди керування яскравістю для пакетної розсилки."""
        if not self.connected or not self.client:
            return False
        try:
            topic = settings.mqtt_topic_command.format(device_id=serial_number)
            payload = {
                "command_id": command.command_id,
                "luminaire_id": command.luminaire_id,
                "position_no": position_no,
                "brightness_pct": command.brightness_pct,
                "source": command.source,
                "priority": command.priority,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            result = self.client.publish(topic, json.dumps(payload), qos=1, retain=False)
            return result.rc == mqtt.MQTT_ERR_SUCCESS
        except Exception as e:
            logger.error("mqtt_publish_fast_error", error=str(e))
            return False
    def send_health_pings(self) -> int:
        """Надіслати ping усім контролерам. Повертає кількість надісланих. Викликається планувальником."""
        if not settings.mqtt_health_enabled:
            return 0
        if not self.connected or not self.client:
            logger.warning("health_ping_skipped_broker_down")
            return 0
        db = next(get_sync_db())
        try:
            serials = [s for (s,) in db.query(Controller.serial_number).all()]
        finally:
            db.close()
        sent = 0
        now = self._now()
        for serial in serials:
            self._pending_ping.setdefault(serial, now)
            payload = {"ping_id": uuid.uuid4().hex[:12], "timestamp": datetime.now(timezone.utc).isoformat()}
            try:
                topic = settings.mqtt_topic_ping.format(device_id=serial)
                res = self.client.publish(topic, json.dumps(payload), qos=0, retain=False)
                sent += 1 if res.rc == mqtt.MQTT_ERR_SUCCESS else 0
            except Exception as e:
                logger.error("health_ping_publish_failed", serial=serial, error=str(e))
        return sent

    def evaluate_health(self) -> None:
        """Оцінити відповіді на ping: відповів → зв'язок є; мовчить довше таймауту → no_link. Викликається кожні кілька секунд."""
        if not settings.mqtt_health_enabled or not self.connected:
            return
        now = self._now()
        for serial, since in list(self._pending_ping.items()):
            if self._last_heard.get(serial, -1.0) >= since:
                self._pending_ping.pop(serial, None)
                continue
            if now - since < settings.mqtt_ping_timeout_sec:
                continue
            self._pending_ping.pop(serial, None)
            if self._link_state.get(serial) is False:
                continue
            db = next(get_sync_db())
            try:
                ctrl = db.query(Controller).filter(Controller.serial_number == serial).first()
                if ctrl is None:
                    continue
                changed = _mark_controller_down(db, ctrl)
                db.commit()
                self._link_state[serial] = False
                logger.warning("controller_link_down", serial=serial, timeout_sec=settings.mqtt_ping_timeout_sec,
                               luminaires_no_link=changed)
            except Exception as e:
                db.rollback()
                logger.error("controller_link_down_failed", serial=serial, error=str(e))
            finally:
                db.close()

    def check_stale_controllers(self, timeout_seconds: Optional[int] = None) -> None:
        """Переводить контролери в offline, якщо немає даних понад N періодів опитування (табл. 2 ТЗ), та піднімає аварію
        no_link для тих, хто мовчить довше за NO_LINK_INCIDENT_AFTER_HOURS (12 год).

        За замовчуванням: 3 періоди × TELEMETRY_POLL_INTERVAL_MINUTES (5 хв) = 15 хв → стан no_link (без аварії).
        Аварія «Середня» — лише при тривалій відсутності зв'язку; наряд автоматично не створюється (лише для critical/high, FR-4.2).
        """
        if timeout_seconds is None:
            timeout_seconds = settings.stale_controller_timeout_seconds
        db = next(get_sync_db())
        try:
            cutoff = datetime.utcnow() - timedelta(seconds=timeout_seconds)
            stale = (
                db.query(Controller)
                .filter(
                    Controller.status == "online",
                    Controller.last_seen_at.isnot(None),
                    Controller.last_seen_at < cutoff,
                )
                .all()
            )
            for ctrl in stale:
                _mark_controller_down(db, ctrl)
                self._link_state[ctrl.serial_number] = False
            db.flush()
            escalated = escalate_prolonged_no_link(db)
            if stale or escalated:
                db.commit()
            if escalated:
                logger.warning("no_link_incidents_created", count=escalated,
                               after_hours=settings.no_link_incident_after_hours)
        except Exception as e:
            db.rollback()
            logger.error("stale_controllers_error", error=str(e))
        finally:
            db.close()

    def publish_command(self, command: BrightnessCommand) -> bool:
        """Публікація команди керування яскравістю."""
        if not self.connected or not self.client:
            logger.warning("mqtt_not_connected")
            return False

        try:
            db = next(get_sync_db())
            try:
                luminaire = db.query(Luminaire).filter(Luminaire.luminaire_id == command.luminaire_id).first()
                if not luminaire or not luminaire.controller:
                    return False

                controller = luminaire.controller
                topic = settings.mqtt_topic_command.format(device_id=controller.serial_number)

                payload = {
                    "command_id": command.command_id,
                    "luminaire_id": command.luminaire_id,
                    "position_no": luminaire.position_no,
                    "brightness_pct": command.brightness_pct,
                    "source": command.source,
                    "priority": command.priority,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }

                result = self.client.publish(topic, json.dumps(payload), qos=1, retain=False)
                result.wait_for_publish(timeout=5)
                return result.rc == mqtt.MQTT_ERR_SUCCESS
            finally:
                db.close()
        except Exception as e:
            logger.error("mqtt_publish_error", error=str(e))
            return False


mqtt_service = MQTTService()


async def publish_brightness_command(command: BrightnessCommand) -> bool:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, mqtt_service.publish_command, command)


@asynccontextmanager
async def mqtt_lifespan():
    if settings.mqtt_enabled:
        mqtt_service.connect()
    try:
        yield
    finally:
        mqtt_service.disconnect()