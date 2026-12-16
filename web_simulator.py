from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Deque, Dict, List, Optional
from zoneinfo import ZoneInfo

import paho.mqtt.client as mqtt
import uvicorn
from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from paho.mqtt.enums import CallbackAPIVersion


def _load_dotenv(path: Path) -> None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv(Path(__file__).resolve().parent / ".env")

MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "street")
MQTT_PASS = os.getenv("MQTT_PASS", "street")

WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0")
WEB_PORT = int(os.getenv("WEB_PORT", "8080"))
OPEN_BROWSER = os.getenv("OPEN_BROWSER", "1") not in ("0", "false", "no")

BASE_LAT = 50.4501
BASE_LON = 30.5234
TELEMETRY_INTERVAL_SEC = float(os.getenv("TELEMETRY_INTERVAL_SEC", "15.0"))
AUTOSAVE = os.getenv("SIMULATOR_AUTOSAVE", "1") not in ("0", "false", "no")
AUTOSAVE_EVERY_SEC = 30

AUTO_MOTION_EVERY = int(os.getenv("AUTO_MOTION_EVERY", "1"))
AUTO_LIGHT_EVERY = int(os.getenv("AUTO_LIGHT_EVERY", "1"))
MOTION_PROBABILITY = float(os.getenv("MOTION_PROBABILITY", "0.25"))
SENSOR_TZ = os.getenv("SENSOR_TIMEZONE", "Europe/Kyiv")
LIGHT_REPORT_SEC = float(os.getenv("LIGHT_REPORT_SEC", "60"))

STATE_FILE = os.getenv("SIMULATOR_STATE_FILE", "simulator_state.json")
ROOT = Path(__file__).resolve().parent
UI_DIR = ROOT / "simulator_ui"
VENDOR_DIR = ROOT / "frontend" / "vendor"

AUTO_INTERVAL_M = 60
AUTO_HIGHWAYS = "motorway|trunk|primary|secondary|tertiary|residential"
OVERPASS_URL = os.getenv("OVERPASS_URL", "").strip()
OVERPASS_ONLY = os.getenv("OVERPASS_ONLY", "0") not in ("0", "false", "no")
PUBLIC_OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]


def _overpass_candidates(url: str) -> List[str]:
    url = url.strip()
    if not url:
        return []
    if url.rstrip("/").endswith("interpreter"):
        return [url]
    root = url if url.endswith("/") else url + "/"
    return [url, root + "interpreter", root + "api/interpreter"]


def _mask_url(url: str) -> str:
    parts = url.split("/")
    for i, part in enumerate(parts):
        if len(part) >= 16 and i > 2:
            parts[i] = part[:8] + "…" + part[-2:]
    return "/".join(parts)


OWN_OVERPASS = [c for u in OVERPASS_URL.split(",") for c in _overpass_candidates(u)]
OVERPASS_URLS = OWN_OVERPASS + ([] if OVERPASS_ONLY and OWN_OVERPASS else PUBLIC_OVERPASS_URLS)

U_NOM = 230.0
COS_PHI = 0.95
STANDBY_W = 0.4

FAULTS: Dict[str, tuple] = {
    "none": ("Норма", "normal"),
    "led_failure": ("Вихід з ладу LED", "broken"),
    "short_circuit": ("Коротке замикання", "short_circuit"),
    "overvoltage": ("Перенапруга", "alarm"),
    "undervoltage": ("Занижена напруга", "alarm"),
    "overheating": ("Перегрів", "alarm"),
    "no_link": ("Лампа не відповідає", "no_link"),
}
_LEGACY_STATE = {"normal": "none", "broken": "led_failure", "short_circuit": "short_circuit", "no_link": "no_link"}
_LEGACY_MODE = {"overvoltage": "overvoltage", "undervoltage": "undervoltage", "overtemp": "overheating",
                "overheating": "overheating"}

_MONTH_T = [-3.5, -2.5, 2.0, 9.5, 15.5, 19.0, 21.0, 20.0, 14.5, 8.5, 2.5, -1.5]
LIGHT_MODES = ("auto", "day", "dusk", "night")

_CYRILLIC_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "h", "ґ": "g", "д": "d", "е": "e", "є": "ie",
    "ж": "zh", "з": "z", "и": "y", "і": "i", "ї": "i", "й": "y", "к": "k", "л": "l",
    "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ь": "", "ю": "yu", "я": "ya",
    "А": "A", "Б": "B", "В": "V", "Г": "H", "Ґ": "G", "Д": "D", "Е": "E", "Є": "Ye",
    "Ж": "Zh", "З": "Z", "И": "Y", "І": "I", "Ї": "Yi", "Й": "Y", "К": "K", "Л": "L",
    "М": "M", "Н": "N", "О": "O", "П": "P", "Р": "R", "С": "S", "Т": "T", "У": "U",
    "Ф": "F", "Х": "Kh", "Ц": "Ts", "Ч": "Ch", "Ш": "Sh", "Щ": "Shch", "Ь": "", "Ю": "Yu", "Я": "Ya",
}


def translit(text: str) -> str:
    return "".join(_CYRILLIC_MAP.get(ch, ch) for ch in text)


def ascii_serial(text: str) -> str:
    s = "".join(ch if ch.isalnum() or ch == "-" else "-" for ch in translit(text)).strip("-")
    return (s or "unknown")[:50]


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def phase_of(position: int) -> int:
    return ((int(position) - 1) % 3) + 1


@dataclass
class SimulatedController:
    serial_number: str
    name: str
    zone: str = "Зона"
    latitude: float = BASE_LAT
    longitude: float = BASE_LON
    status: str = "online"
    is_simulator: bool = True
    created_at: str = ""
    lost_phases: List[int] = field(default_factory=list)
    phase_until: Optional[float] = None
    offline_until: Optional[float] = None
    grid_v: float = U_NOM

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SimulatedLuminaire:
    luminaire_id: int
    controller_serial: str
    position: int
    name: str
    rated_power_w: float
    latitude: float
    longitude: float
    brightness_pct: int = 70
    target_brightness_pct: int = 70
    current_brightness_pct: int = 70
    fault: str = "none"
    fault_until: Optional[float] = None
    state: str = "normal"
    fault_mode: str = "none"
    effective: str = "none"
    voltage_v: float = U_NOM
    current_a: float = 0.0
    power_w: float = 0.0
    temperature_c: float = 5.0
    cos_phi: Optional[float] = None
    energy_wh: float = 0.0
    last_update: str = ""

    @property
    def phase(self) -> int:
        return phase_of(self.position)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["phase"] = self.phase
        d["position_no"] = self.position
        return d


@dataclass
class SimulatedSensor:
    sensor_id: int
    controller_serial: str
    position_no: int
    sensor_type: str
    latitude: float
    longitude: float
    name: str = "Датчик"
    is_active: bool = True
    reading_value: float = 0.0
    last_update: str = ""
    luminaire_id: Optional[int] = None
    auto: bool = False
    manual_override: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _local_now() -> datetime:
    return datetime.now(ZoneInfo(SENSOR_TZ))


def _sun_hours(now: datetime) -> tuple[float, float]:
    doy = now.timetuple().tm_yday
    k = math.cos(2 * math.pi * (doy - 172) / 365.0)
    day_len = 12.25 + 4.1 * k
    noon = 12.6 + 0.4 * k
    return noon - day_len / 2, noon + day_len / 2


def simulate_lux(now: Optional[datetime] = None, mode: str = "auto") -> float:
    if mode == "night":
        return round(random.uniform(0.5, 4.0), 1)
    if mode == "dusk":
        return round(random.uniform(15, 60), 1)
    if mode == "day":
        return round(random.uniform(9000, 16000), 1)
    now = now or _local_now()
    hour = now.hour + now.minute / 60.0
    sunrise, sunset = _sun_hours(now)
    if sunrise <= hour <= sunset:
        daylight = math.sin(math.pi * (hour - sunrise) / (sunset - sunrise))
        base = 200.0 + 19800.0 * daylight
    elif sunrise - 1.0 <= hour < sunrise or sunset < hour <= sunset + 1.0:
        base = 20.0 + random.uniform(0, 80)
    else:
        base = random.uniform(0.5, 5.0)
    return round(max(0.0, base * random.uniform(0.93, 1.07)), 1)


def is_daytime(mode: str = "auto") -> bool:
    if mode in ("night", "dusk"):
        return False
    if mode == "day":
        return True
    now = _local_now()
    sunrise, sunset = _sun_hours(now)
    return sunrise <= now.hour + now.minute / 60.0 <= sunset


def simulate_motion(mode: str = "auto") -> float:
    p = MOTION_PROBABILITY * (0.4 if is_daytime(mode) else 1.0)
    return 1.0 if random.random() < p else 0.0


def ambient_temp_c(now: Optional[datetime] = None) -> float:
    now = now or _local_now()
    base = _MONTH_T[now.month - 1]
    amp = 3.0 if now.month in (11, 12, 1, 2) else 5.5
    h = now.hour + now.minute / 60.0
    return base + amp * math.sin(2 * math.pi * (h - 9.0) / 24.0)


class WebSimulator:
    def __init__(self) -> None:
        self.app = FastAPI(title="Street Lighting Web Simulator")
        self.controllers: Dict[str, SimulatedController] = {}
        self.luminaires: Dict[int, SimulatedLuminaire] = {}
        self.sensors: Dict[int, SimulatedSensor] = {}
        self.history: Dict[int, Deque[list]] = {}
        self._next_luminaire_id = 1
        self._next_sensor_id = 1
        self.websockets: set[WebSocket] = set()
        self.mqtt_client: Optional[mqtt.Client] = None
        self.mqtt_connected = False
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.running = False

        self.interval = TELEMETRY_INTERVAL_SEC
        self.paused = False
        self.light_mode = "auto"
        self._kick: Optional[asyncio.Event] = None
        self._last_tick = time.time()
        self.tick_no = 0

        self.log: Deque[dict] = deque(maxlen=600)
        self._log_seq = 0
        self._log_pending: List[dict] = []
        self.stats = {"telemetry": 0, "sensor": 0, "commands": 0, "acks": 0, "pings": 0,
                      "registrations": 0, "faults": 0, "repairs": 0}
        self._walks: Dict[str, asyncio.Task] = {}
        self._reg_pending: set[str] = set()
        self._pending_lum_updates: set[int] = set()
        self._light_sent: Dict[int, tuple] = {}
        self._rate: Deque[tuple] = deque(maxlen=20)
        self._saved_hash = ""
        self.saved_at: Optional[str] = None
        self._setup_routes()

    def _log(self, kind: str, text: str, level: str = "info", serial: Optional[str] = None,
             lid: Optional[int] = None) -> None:
        self._log_seq += 1
        item = {"id": self._log_seq, "ts": utcnow_iso(), "kind": kind, "level": level, "text": text,
                "serial": serial, "lid": lid}
        self.log.append(item)
        self._log_pending.append(item)

    def _effective(self, lum: SimulatedLuminaire) -> str:
        ctrl = self.controllers.get(lum.controller_serial)
        if ctrl is None or ctrl.status != "online":
            return "offline"
        if lum.phase in ctrl.lost_phases:
            return "phase_loss"
        return lum.fault

    def _refresh_state(self, lum: SimulatedLuminaire) -> None:
        eff = self._effective(lum)
        lum.effective = eff
        if eff == "offline":
            lum.state = "no_link"
        elif eff == "phase_loss":
            lum.state = "alarm"
        else:
            lum.state = FAULTS.get(eff, ("", "normal"))[1]
        lum.fault_mode = {"overvoltage": "overvoltage", "undervoltage": "undervoltage",
                          "overheating": "overtemp"}.get(lum.fault, "none")

    def _set_fault(self, lum: SimulatedLuminaire, fault: str, duration_s: Optional[float] = None,
                   source: str = "") -> None:
        if fault not in FAULTS:
            raise HTTPException(status_code=400, detail=f"Невідома несправність: {fault}")
        prev = lum.fault
        lum.fault = fault
        lum.fault_until = (time.time() + float(duration_s)) if (fault != "none" and duration_s) else None
        self._refresh_state(lum)
        if fault == prev:
            return
        where = f"#{lum.luminaire_id} {lum.name} ({lum.controller_serial}, поз. {lum.position})"
        if fault == "none":
            self.stats["repairs"] += 1
            self._log("repair", f"Відремонтовано: {where}{(' — ' + source) if source else ''}", "ok",
                      lum.controller_serial, lum.luminaire_id)
        else:
            self.stats["faults"] += 1
            tail = f", авторемонт через {self._dur(duration_s)}" if duration_s else ""
            self._log("fault", f"{FAULTS[fault][0]}: {where}{tail}{(' — ' + source) if source else ''}", "bad",
                      lum.controller_serial, lum.luminaire_id)

    @staticmethod
    def _dur(sec: Optional[float]) -> str:
        sec = int(sec or 0)
        if sec >= 3600:
            return f"{sec // 3600} год {sec % 3600 // 60} хв".replace(" 0 хв", "")
        if sec >= 60:
            return f"{sec // 60} хв" + (f" {sec % 60} с" if sec % 60 else "")
        return f"{sec} с"

    def _apply_legacy(self, lum: SimulatedLuminaire, payload: dict) -> Optional[str]:
        """state / fault_mode зі старого API → fault."""
        if "fault" in payload:
            return str(payload["fault"])
        if "state" in payload:
            st = str(payload["state"])
            if st == "alarm":
                return _LEGACY_MODE.get(str(payload.get("fault_mode", lum.fault_mode)), "overvoltage")
            if st in _LEGACY_STATE:
                return _LEGACY_STATE[st]
            raise HTTPException(status_code=400, detail=f"Невідомий стан: {st}")
        if "fault_mode" in payload and lum.state == "alarm":
            return _LEGACY_MODE.get(str(payload["fault_mode"]), lum.fault)
        return None

    def _ensure_default_sensors(self, lum: SimulatedLuminaire) -> int:
        created = 0
        for sensor_type, every, title in (
            ("motion", AUTO_MOTION_EVERY, "Датчик руху"),
            ("light", AUTO_LIGHT_EVERY, "Датчик освітленості"),
        ):
            if every <= 0 or lum.position % every != 0:
                continue
            if any(s.luminaire_id == lum.luminaire_id and s.sensor_type == sensor_type for s in self.sensors.values()):
                continue
            legacy = next(
                (s for s in self.sensors.values()
                 if s.luminaire_id is None and s.controller_serial == lum.controller_serial
                 and s.position_no == lum.position and s.sensor_type == sensor_type),
                None,
            )
            if legacy:
                legacy.luminaire_id = lum.luminaire_id
                continue
            sid = self._next_sensor_id
            self._next_sensor_id += 1
            self.sensors[sid] = SimulatedSensor(
                sensor_id=sid, controller_serial=lum.controller_serial, position_no=lum.position,
                sensor_type=sensor_type, latitude=lum.latitude, longitude=lum.longitude,
                name=f"{title} · {lum.name}", luminaire_id=lum.luminaire_id, auto=True,
                reading_value=simulate_lux(mode=self.light_mode) if sensor_type == "light" else 0.0,
            )
            created += 1
        return created

    def _ensure_all_sensors(self) -> int:
        return sum(self._ensure_default_sensors(l) for l in list(self.luminaires.values()))

    def _drop_lamp_sensors(self, lum: SimulatedLuminaire) -> int:
        ids = [sid for sid, s in self.sensors.items() if s.luminaire_id == lum.luminaire_id]
        for sid in ids:
            del self.sensors[sid]
        return len(ids)

    def _sync_lamp_sensors(self, lum: SimulatedLuminaire) -> None:
        for s in self.sensors.values():
            if s.luminaire_id == lum.luminaire_id:
                s.controller_serial = lum.controller_serial
                s.position_no = lum.position
                s.latitude = lum.latitude
                s.longitude = lum.longitude

    def _update_sensor_reading(self, s: SimulatedSensor) -> None:
        if s.manual_override:
            return
        s.reading_value = simulate_motion(self.light_mode) if s.sensor_type == "motion" else simulate_lux(mode=self.light_mode)

    def _new_luminaire(self, serial: str, position: int, name: str, rated_power_w: float,
                       lat: float, lon: float, brightness: int = 70, fault: str = "none",
                       auto_sensors: bool = True) -> SimulatedLuminaire:
        lid = self._next_luminaire_id
        self._next_luminaire_id += 1
        b = max(0, min(100, int(brightness)))
        lum = SimulatedLuminaire(
            luminaire_id=lid, controller_serial=serial, position=position, name=name,
            rated_power_w=float(rated_power_w), latitude=float(lat), longitude=float(lon),
            brightness_pct=b, target_brightness_pct=b, current_brightness_pct=b,
            temperature_c=round(ambient_temp_c(), 1),
        )
        lum.fault = fault if fault in FAULTS else "none"
        self.luminaires[lid] = lum
        self._refresh_state(lum)
        if auto_sensors:
            self._ensure_default_sensors(lum)
        return lum

    def _unique_serial(self, base: str) -> str:
        base = ascii_serial(base)[:44]
        serial, k = base, 1
        while serial in self.controllers:
            serial = f"{base}-{k}"
            k += 1
        return serial

    def _new_controller(self, serial: str, name: str, zone: str, lat: float, lon: float) -> SimulatedController:
        ctrl = SimulatedController(
            serial_number=serial, name=name[:100], zone=(zone or "Зона")[:100],
            latitude=float(lat), longitude=float(lon), created_at=utcnow_iso(),
            grid_v=round(U_NOM + random.uniform(-3, 3), 1),
        )
        self.controllers[serial] = ctrl
        return ctrl

    @staticmethod
    def _offset(lat: float, lon: float, dist_m: float, bearing_deg: float) -> tuple[float, float]:
        b = math.radians(bearing_deg)
        dlat = dist_m * math.cos(b) / 111_320.0
        dlon = dist_m * math.sin(b) / (111_320.0 * math.cos(math.radians(lat)))
        return lat + dlat, lon + dlon

    def _generate_street(self, payload: dict) -> dict:
        name = str(payload.get("name") or "Вулиця").strip()[:80]
        zone = str(payload.get("zone") or name).strip()[:100]
        lat = float(payload.get("latitude", BASE_LAT))
        lon = float(payload.get("longitude", BASE_LON))
        count = max(1, min(200, int(payload.get("count", 10))))
        spacing = max(10.0, min(500.0, float(payload.get("spacing_m", 35))))
        bearing = float(payload.get("bearing_deg", 90)) % 360
        power = max(1.0, min(1000.0, float(payload.get("rated_power_w", 100))))
        serial = str(payload.get("serial_number") or "").strip()
        serial = ascii_serial(serial) if serial else self._unique_serial(f"SIM-{name}")
        if serial in self.controllers:
            raise HTTPException(status_code=409, detail="Контролер з таким серійним номером вже існує")
        mid_lat, mid_lon = self._offset(lat, lon, spacing * (count - 1) / 2, bearing)
        ctrl = self._new_controller(serial, f"ШУВО {name}", zone, mid_lat, mid_lon)
        created_sensors = len(self.sensors)
        for pos in range(1, count + 1):
            la, lo = self._offset(lat, lon, spacing * (pos - 1), bearing)
            side = 6.0 if pos % 2 else -6.0
            la, lo = self._offset(la, lo, side, bearing + 90)
            self._new_luminaire(serial, pos, f"{name}, опора {pos}", power, la, lo)
        self._log("ctrl", f"Згенеровано вулицю «{name}»: ШУВО {serial}, {count} світильників через {spacing:.0f} м",
                  "ok", serial)
        self._register_controller(ctrl)
        return {"serial_number": serial, "luminaires_created": count,
                "sensors_created": len(self.sensors) - created_sensors}

    def _setup_routes(self) -> None:
        app = self.app

        @app.get("/")
        async def index():
            return FileResponse(UI_DIR / "index.html", headers={"Cache-Control": "no-cache"})

        if UI_DIR.is_dir():
            app.mount("/ui", StaticFiles(directory=UI_DIR), name="ui")
        if VENDOR_DIR.is_dir():
            app.mount("/vendor", StaticFiles(directory=VENDOR_DIR), name="vendor")

        @app.get("/api/sim")
        async def get_sim():
            return self._sim_status()

        @app.patch("/api/sim")
        async def patch_sim(payload: dict = Body(...)):
            if "interval" in payload:
                self.interval = max(1.0, min(300.0, float(payload["interval"])))
                self._rate.clear()
                self._log("sim", f"Інтервал телеметрії: {self.interval:g} с")
            if "paused" in payload:
                self.paused = bool(payload["paused"])
                self._log("sim", "Телеметрію призупинено" if self.paused else "Телеметрію відновлено",
                          "warn" if self.paused else "ok")
            if "light_mode" in payload:
                mode = str(payload["light_mode"])
                if mode not in LIGHT_MODES:
                    raise HTTPException(status_code=400, detail="light_mode: auto | day | dusk | night")
                self.light_mode = mode
                for s in self.sensors.values():
                    if s.sensor_type == "light":
                        s.manual_override = False
                        s.reading_value = simulate_lux(mode=mode)
                self._log("sim", f"Освітленість: {dict(auto='за часом доби', day='день', dusk='сутінки', night='ніч')[mode]}")
            self._kick_tick()
            return self._sim_status()

        @app.post("/api/sim/tick")
        async def tick_now():
            self._kick_tick(force=True)
            return {"ok": True}

        @app.get("/api/log")
        async def get_log(limit: int = 300):
            return {"items": list(self.log)[-max(1, min(600, limit)):]}

        @app.delete("/api/log")
        async def clear_log():
            self.log.clear()
            return {"ok": True}

        @app.get("/api/controllers")
        async def list_controllers():
            return {"controllers": [c.to_dict() for c in self.controllers.values()]}

        @app.post("/api/controllers")
        async def add_controller(payload: dict = Body(...)):
            serial = ascii_serial(str(payload.get("serial_number", "")))
            if not serial or serial == "unknown":
                raise HTTPException(status_code=400, detail="serial_number обов'язковий")
            if serial in self.controllers:
                raise HTTPException(status_code=409, detail="Контролер з таким серійним номером вже існує")
            ctrl = self._new_controller(
                serial, str(payload.get("name") or f"Контролер {serial}"), str(payload.get("zone") or "Зона"),
                float(payload.get("latitude", BASE_LAT)), float(payload.get("longitude", BASE_LON)),
            )
            if str(payload.get("status", "online")) == "offline":
                ctrl.status = "offline"
            self._log("ctrl", f"Додано контролер {serial} ({ctrl.name})", "ok", serial)
            await self._push_init()
            return ctrl.to_dict()

        @app.patch("/api/controllers/{serial}")
        async def update_controller(serial: str, payload: dict = Body(...)):
            ctrl = self._ctrl(serial)
            for key in ("name", "zone"):
                if key in payload:
                    setattr(ctrl, key, str(payload[key])[:100])
            for key in ("latitude", "longitude"):
                if key in payload:
                    setattr(ctrl, key, float(payload[key]))
            if "status" in payload:
                self._set_online(ctrl, str(payload["status"]) == "online", payload.get("duration_s"))
            await self._push_init()
            return ctrl.to_dict()

        @app.delete("/api/controllers/{serial}")
        async def delete_controller(serial: str):
            self._ctrl(serial)
            to_delete = [lid for lid, l in self.luminaires.items() if l.controller_serial == serial]
            for lid in to_delete:
                del self.luminaires[lid]
                self.history.pop(lid, None)
            for sid in [sid for sid, s in self.sensors.items() if s.controller_serial == serial]:
                del self.sensors[sid]
            del self.controllers[serial]
            self._log("ctrl", f"Видалено контролер {serial} і {len(to_delete)} світильників", "warn", serial)
            await self._push_init()
            return {"deleted": serial, "removed_luminaires": to_delete}

        @app.post("/api/controllers/{serial}/phase")
        async def controller_phase(serial: str, payload: dict = Body(...)):
            ctrl = self._ctrl(serial)
            phase = int(payload.get("phase", 1))
            if phase not in (1, 2, 3):
                raise HTTPException(status_code=400, detail="phase: 1, 2 або 3")
            self._set_phase(ctrl, phase, bool(payload.get("lost", True)), payload.get("duration_s"))
            await self._push_init()
            return ctrl.to_dict()

        @app.post("/api/controllers/{serial}/brightness")
        async def controller_brightness(serial: str, payload: dict = Body(...)):
            self._ctrl(serial)
            val = max(0, min(100, int(payload.get("brightness_pct", 70))))
            n = 0
            for l in self.luminaires.values():
                if l.controller_serial == serial:
                    l.target_brightness_pct = l.brightness_pct = l.current_brightness_pct = val
                    n += 1
            self._log("sim", f"{serial}: яскравість {val}% на {n} світильниках (локально)", serial=serial)
            await self._push_init()
            return {"ok": True, "luminaires": n}

        @app.post("/api/controllers/{serial}/repair")
        async def controller_repair(serial: str):
            ctrl = self._ctrl(serial)
            n = self._repair(ctrl)
            await self._push_init()
            return {"ok": True, "repaired": n}

        @app.post("/api/controllers/{serial}/register")
        async def controller_register(serial: str):
            ok = self._register_controller(self._ctrl(serial))
            if not ok:
                raise HTTPException(status_code=409, detail="Немає MQTT-з'єднання або в контролера немає світильників")
            return {"ok": True}

        @app.get("/api/luminaires")
        async def list_luminaires(controller_serial: Optional[str] = None):
            items = [l for l in self.luminaires.values()
                     if not controller_serial or l.controller_serial == controller_serial]
            return {"luminaires": [l.to_dict() for l in items]}

        @app.get("/api/controllers/{serial}/luminaires")
        async def list_controller_luminaires(serial: str):
            self._ctrl(serial)
            return {"luminaires": [l.to_dict() for l in self.luminaires.values() if l.controller_serial == serial]}

        @app.post("/api/luminaires")
        async def add_luminaire(payload: dict = Body(...)):
            serial = str(payload.get("controller_serial", "")).strip()
            ctrl = self.controllers.get(serial)
            if not ctrl:
                raise HTTPException(status_code=400, detail="Контролер не знайдено")
            used = {l.position for l in self.luminaires.values() if l.controller_serial == serial}
            position = int(payload.get("position") or (max(used) + 1 if used else 1))
            if position <= 0:
                raise HTTPException(status_code=400, detail="position має бути > 0")
            if position in used:
                raise HTTPException(status_code=409, detail="Така позиція вже зайнята для цього контролера")
            tmp = SimulatedLuminaire(0, serial, position, "", 0, 0, 0)
            fault = self._apply_legacy(tmp, payload) or "none"
            lum = self._new_luminaire(
                serial, position, str(payload.get("name") or f"Світильник {position}"),
                float(payload.get("rated_power_w", 100)),
                float(payload.get("latitude", ctrl.latitude)), float(payload.get("longitude", ctrl.longitude)),
                int(payload.get("brightness_pct", 70)), fault, bool(payload.get("auto_sensors", True)),
            )
            sensors_created = sum(1 for s in self.sensors.values() if s.luminaire_id == lum.luminaire_id)
            self._log("ctrl", f"Додано світильник #{lum.luminaire_id} ({serial}, поз. {position})", "ok",
                      serial, lum.luminaire_id)
            self._schedule_register(serial)
            await self._push_init()
            return {**lum.to_dict(), "sensors_created": sensors_created}

        @app.get("/api/luminaires/{lid}")
        async def get_luminaire(lid: int):
            return self._lum(lid).to_dict()

        @app.get("/api/luminaires/{lid}/history")
        async def luminaire_history(lid: int):
            self._lum(lid)
            return {"luminaire_id": lid, "cols": ["ts", "V", "I", "P", "T", "B"],
                    "items": list(self.history.get(lid, []))}

        @app.patch("/api/luminaires/{lid}")
        async def update_luminaire(lid: int, payload: dict = Body(...)):
            lum = self._lum(lid)
            structural = False
            if "controller_serial" in payload:
                new_serial = str(payload["controller_serial"])
                if new_serial not in self.controllers:
                    raise HTTPException(status_code=400, detail="Контролер не знайдено")
                lum.controller_serial = new_serial
                structural = True
            if "position" in payload:
                pos = int(payload["position"])
                if pos <= 0:
                    raise HTTPException(status_code=400, detail="position має бути > 0")
                if any(l.controller_serial == lum.controller_serial and l.position == pos and l is not lum
                       for l in self.luminaires.values()):
                    raise HTTPException(status_code=409, detail="Така позиція вже зайнята для цього контролера")
                lum.position = pos
                structural = True
            if "name" in payload:
                lum.name = str(payload["name"])[:100]
            if "rated_power_w" in payload:
                lum.rated_power_w = max(1.0, float(payload["rated_power_w"]))
            if "latitude" in payload:
                lum.latitude = float(payload["latitude"])
            if "longitude" in payload:
                lum.longitude = float(payload["longitude"])
            if "brightness_pct" in payload:
                val = max(0, min(100, int(payload["brightness_pct"])))
                lum.target_brightness_pct = lum.brightness_pct = lum.current_brightness_pct = val
            fault = self._apply_legacy(lum, payload)
            if fault is not None:
                self._set_fault(lum, fault, payload.get("duration_s"), "вручну")
            self._sync_lamp_sensors(lum)
            self._refresh_state(lum)
            if structural:
                self._schedule_register(lum.controller_serial)
            await self._broadcast({"type": "luminaires", "luminaires": [lum.to_dict()]})
            return lum.to_dict()

        @app.post("/api/luminaires/{lid}/fault")
        async def luminaire_fault(lid: int, payload: dict = Body(...)):
            lum = self._lum(lid)
            self._set_fault(lum, str(payload.get("fault", "none")), payload.get("duration_s"), "вручну")
            await self._broadcast({"type": "luminaires", "luminaires": [lum.to_dict()]})
            if payload.get("publish", True):
                self._kick_tick(force=True)
            return lum.to_dict()

        @app.delete("/api/luminaires/{lid}")
        async def delete_luminaire(lid: int):
            lum = self._lum(lid)
            del self.luminaires[lid]
            self.history.pop(lid, None)
            removed = self._drop_lamp_sensors(lum)
            self._log("ctrl", f"Видалено світильник #{lid} ({lum.controller_serial}, поз. {lum.position})",
                      "warn", lum.controller_serial, lid)
            await self._push_init()
            return {"deleted": lid, "removed_sensors": removed}

        @app.get("/api/sensors")
        async def list_sensors(controller_serial: Optional[str] = None):
            items = [s for s in self.sensors.values() if not controller_serial or s.controller_serial == controller_serial]
            return {"sensors": [s.to_dict() for s in items]}

        @app.get("/api/controllers/{serial}/sensors")
        async def list_controller_sensors(serial: str):
            self._ctrl(serial)
            return {"sensors": [s.to_dict() for s in self.sensors.values() if s.controller_serial == serial]}

        @app.post("/api/sensors")
        async def add_sensor(payload: dict = Body(...)):
            serial = str(payload.get("controller_serial", "")).strip()
            if serial not in self.controllers:
                raise HTTPException(status_code=400, detail="Контролер не знайдено")
            position_no = int(payload.get("position_no", 1))
            if position_no <= 0:
                raise HTTPException(status_code=400, detail="position_no має бути > 0")
            sensor_type = str(payload.get("sensor_type", "motion")).lower()
            if sensor_type not in ("motion", "light"):
                raise HTTPException(status_code=400, detail="sensor_type має бути 'motion' або 'light'")
            sid = self._next_sensor_id
            self._next_sensor_id += 1
            lum = next((l for l in self.luminaires.values()
                        if l.controller_serial == serial and l.position == position_no), None)
            sensor = SimulatedSensor(
                sensor_id=sid, controller_serial=serial, position_no=position_no, sensor_type=sensor_type,
                name=str(payload.get("name", f"Датчик {sid}")),
                latitude=float(payload.get("latitude", lum.latitude if lum else BASE_LAT)),
                longitude=float(payload.get("longitude", lum.longitude if lum else BASE_LON)),
                is_active=bool(payload.get("is_active", True)),
                reading_value=float(payload.get("reading_value", 0.0)),
                luminaire_id=lum.luminaire_id if lum else None,
            )
            self.sensors[sid] = sensor
            self._schedule_register(serial)
            await self._push_init()
            return sensor.to_dict()

        @app.get("/api/sensors/{sid}")
        async def get_sensor(sid: int):
            return self._sensor(sid).to_dict()

        @app.patch("/api/sensors/{sid}")
        async def update_sensor(sid: int, payload: dict = Body(...)):
            sensor = self._sensor(sid)
            if "controller_serial" in payload:
                sensor.controller_serial = str(payload["controller_serial"])
            if "position_no" in payload:
                sensor.position_no = int(payload["position_no"])
            if "sensor_type" in payload:
                st = str(payload["sensor_type"]).lower()
                if st not in ("motion", "light"):
                    raise HTTPException(status_code=400, detail="sensor_type має бути 'motion' або 'light'")
                sensor.sensor_type = st
            if "name" in payload:
                sensor.name = str(payload["name"])
            if "latitude" in payload:
                sensor.latitude = float(payload["latitude"])
            if "longitude" in payload:
                sensor.longitude = float(payload["longitude"])
            if "is_active" in payload:
                sensor.is_active = bool(payload["is_active"])
            if "reading_value" in payload:
                sensor.reading_value = max(0.0, float(payload["reading_value"]))
                sensor.manual_override = bool(payload.get("manual_override", True))
                sensor.last_update = utcnow_iso()
                if self._ctrl_online(sensor.controller_serial) and sensor.is_active:
                    self._publish_sensor(sensor)
                    self._light_sent[sensor.sensor_id] = (time.time(), sensor.reading_value)
            elif "manual_override" in payload:
                sensor.manual_override = bool(payload["manual_override"])
                if not sensor.manual_override:
                    self._update_sensor_reading(sensor)
            await self._broadcast({"type": "sensors", "sensors": [sensor.to_dict()]})
            return sensor.to_dict()

        @app.post("/api/sensors/{sid}/trigger")
        async def trigger_sensor(sid: int, payload: Optional[dict] = Body(None)):
            sensor = self._sensor(sid)
            if not self._ctrl_online(sensor.controller_serial):
                raise HTTPException(status_code=409, detail="Контролер офлайн — датчик не може передати подію")
            direction = (payload or {}).get("direction")
            self._fire_sensor(sensor, direction if direction in ("forward", "backward") else None)
            self._log("sensor", f"Спрацював {sensor.name} ({sensor.controller_serial}, поз. {sensor.position_no})",
                      serial=sensor.controller_serial, lid=sensor.luminaire_id)
            await self._broadcast({"type": "sensors", "sensors": [sensor.to_dict()]})
            return sensor.to_dict()

        @app.post("/api/sensors/auto")
        async def auto_sensors():
            created = self._ensure_all_sensors()
            for serial in {s.controller_serial for s in self.sensors.values()}:
                self._schedule_register(serial)
            await self._push_init()
            return {"ok": True, "created": created, "sensors": len(self.sensors)}

        @app.delete("/api/sensors/{sid}")
        async def delete_sensor(sid: int):
            self._sensor(sid)
            del self.sensors[sid]
            await self._push_init()
            return {"deleted": sid}

        @app.post("/api/scenario")
        async def scenario(payload: dict = Body(...)):
            result = await self._run_scenario(payload)
            await self._push_init()
            self._kick_tick(force=True)
            return result

        @app.post("/api/generate")
        async def generate(payload: dict = Body(...)):
            result = self._generate_street(payload)
            await self._push_init()
            return {"ok": True, **result}

        @app.post("/api/auto-create")
        async def auto_create(payload: dict = Body(...)):
            district = str(payload.get("district", "")).strip()
            if not district:
                raise HTTPException(status_code=400, detail="district обов'язковий")
            interval = max(20, min(500, int(payload.get("interval_m", AUTO_INTERVAL_M))))
            self._log("sim", f"Пошук доріг: «{district}» (OpenStreetMap)…")
            try:
                geo, ways = await asyncio.to_thread(self._fetch_roads, district)
            except Exception as e:
                self._log("sim", f"Автостворення не вдалося: {e}", "bad")
                return {"ok": False, "controllers_created": 0, "luminaires_created": 0, "error": str(e)}
            result = self._build_from_ways(district, geo, ways, interval)
            await self._push_init()
            return {"ok": True, **result}

        @app.websocket("/ws")
        async def ws_endpoint(websocket: WebSocket):
            await websocket.accept()
            self.websockets.add(websocket)
            try:
                await websocket.send_json(self._init_message())
                await websocket.send_json({"type": "log", "items": list(self.log)[-200:], "reset": True})
                while True:
                    await websocket.receive_text()
            except WebSocketDisconnect:
                pass
            except Exception:
                pass
            finally:
                self.websockets.discard(websocket)

        @app.get("/api/state")
        async def get_state():
            return {
                "controllers": [c.to_dict() for c in self.controllers.values()],
                "luminaires": [l.to_dict() for l in self.luminaires.values()],
                "sensors": [s.to_dict() for s in self.sensors.values()],
                "next_luminaire_id": self._next_luminaire_id,
                "next_sensor_id": self._next_sensor_id,
            }

        @app.post("/api/save")
        async def save_state():
            return {"ok": True, **self._save_state()}

        @app.post("/api/load")
        async def load_state():
            self._load_state()
            for ctrl in self.controllers.values():
                self._register_controller(ctrl)
            await self._push_init()
            return {"ok": True, "controllers": len(self.controllers), "luminaires": len(self.luminaires),
                    "sensors": len(self.sensors)}

        @app.post("/api/reset")
        async def reset_all():
            for t in self._walks.values():
                t.cancel()
            for ctrl in self.controllers.values():
                self._publish_status(ctrl, "offline")
            self.controllers.clear()
            self.luminaires.clear()
            self.sensors.clear()
            self.history.clear()
            self._next_luminaire_id = self._next_sensor_id = 1
            self._log("sim", "Симулятор очищено", "warn")
            await self._push_init()
            return {"ok": True}

    def _ctrl(self, serial: str) -> SimulatedController:
        ctrl = self.controllers.get(serial)
        if not ctrl:
            raise HTTPException(status_code=404, detail="Контролер не знайдено")
        return ctrl

    def _lum(self, lid: int) -> SimulatedLuminaire:
        lum = self.luminaires.get(lid)
        if not lum:
            raise HTTPException(status_code=404, detail="Світильник не знайдено")
        return lum

    def _sensor(self, sid: int) -> SimulatedSensor:
        s = self.sensors.get(sid)
        if not s:
            raise HTTPException(status_code=404, detail="Датчик не знайдено")
        return s

    def _ctrl_online(self, serial: str) -> bool:
        c = self.controllers.get(serial)
        return bool(c and c.status == "online")

    def _sim_status(self) -> dict:
        total_p = sum(l.power_w for l in self.luminaires.values() if l.state != "no_link")
        counts: Dict[str, int] = {}
        for l in self.luminaires.values():
            counts[l.state] = counts.get(l.state, 0) + 1
        return {
            "type": "status",
            "mqtt": self.mqtt_connected,
            "broker": f"{MQTT_HOST}:{MQTT_PORT}",
            "interval": self.interval,
            "paused": self.paused,
            "light_mode": self.light_mode,
            "tick": self.tick_no,
            "next_tick_in": max(0.0, self.interval - (time.time() - self._last_tick)),
            "stats": self.stats,
            "counts": counts,
            "power_w": round(total_p, 1),
            "energy_kwh": round(sum(l.energy_wh for l in self.luminaires.values()) / 1000.0, 3),
            "ambient_c": round(ambient_temp_c(), 1),
            "daytime": is_daytime(self.light_mode),
            "saved_at": self.saved_at,
            "autosave": AUTOSAVE,
            "walks": sorted(self._walks.keys()),
            "msg_rate": self._msg_rate(),
        }

    def _msg_rate(self) -> float:
        if len(self._rate) < 2:
            n = sum(1 for l in self.luminaires.values() if self._ctrl_online(l.controller_serial))
            return round(n / max(self.interval, 1.0), 1)
        span = self._rate[-1][0] - self._rate[0][0]
        return round(sum(c for _, c in list(self._rate)[1:]) / span, 1) if span > 0 else 0.0

    def _init_message(self) -> dict:
        return {
            "type": "init",
            "controllers": [c.to_dict() for c in self.controllers.values()],
            "luminaires": [l.to_dict() for l in self.luminaires.values()],
            "sensors": [s.to_dict() for s in self.sensors.values()],
            "faults": {k: v[0] for k, v in FAULTS.items()},
            "status": self._sim_status(),
        }

    async def _push_init(self) -> None:
        for l in self.luminaires.values():
            self._refresh_state(l)
        await self._broadcast(self._init_message())

    def _kick_tick(self, force: bool = False) -> None:
        if force:
            self._last_tick = 0.0
        if self._kick is not None:
            self._kick.set()

    def _set_online(self, ctrl: SimulatedController, online: bool, duration_s=None) -> None:
        new = "online" if online else "offline"
        ctrl.offline_until = (time.time() + float(duration_s)) if (not online and duration_s) else None
        if ctrl.status == new:
            return
        ctrl.status = new
        for l in self.luminaires.values():
            if l.controller_serial == ctrl.serial_number:
                self._refresh_state(l)
        if online:
            self._log("ctrl", f"{ctrl.serial_number}: зв'язок відновлено", "ok", ctrl.serial_number)
            self._publish_status(ctrl, "online")
            self._register_controller(ctrl)
            self._kick_tick(force=True)
        else:
            tail = f" на {self._dur(duration_s)}" if duration_s else ""
            self._log("ctrl", f"{ctrl.serial_number}: контролер вимкнено{tail} (немає телеметрії, ping без відповіді)",
                      "bad", ctrl.serial_number)
            self._publish_status(ctrl, "offline")

    def _set_phase(self, ctrl: SimulatedController, phase: int, lost: bool, duration_s=None) -> None:
        phases = set(ctrl.lost_phases)
        changed = (phase in phases) != lost
        (phases.add if lost else phases.discard)(phase)
        ctrl.lost_phases = sorted(phases)
        ctrl.phase_until = (time.time() + float(duration_s)) if (ctrl.lost_phases and duration_s) else (
            ctrl.phase_until if ctrl.lost_phases else None)
        for l in self.luminaires.values():
            if l.controller_serial == ctrl.serial_number:
                self._refresh_state(l)
        if changed:
            n = sum(1 for l in self.luminaires.values()
                    if l.controller_serial == ctrl.serial_number and l.phase == phase)
            if lost:
                tail = f", авторемонт через {self._dur(duration_s)}" if duration_s else ""
                self.stats["faults"] += 1
                self._log("fault", f"{ctrl.serial_number}: обрив фази L{phase} — {n} світильників без живлення{tail}",
                          "bad", ctrl.serial_number)
            else:
                self.stats["repairs"] += 1
                self._log("repair", f"{ctrl.serial_number}: фазу L{phase} відновлено", "ok", ctrl.serial_number)

    def _repair(self, ctrl: Optional[SimulatedController] = None) -> int:
        n = 0
        ctrls = [ctrl] if ctrl else list(self.controllers.values())
        for c in ctrls:
            for p in list(c.lost_phases):
                self._set_phase(c, p, False)
                n += 1
            if c.status != "online":
                self._set_online(c, True)
                n += 1
        serials = {c.serial_number for c in ctrls}
        for l in self.luminaires.values():
            if l.controller_serial in serials and l.fault != "none":
                self._set_fault(l, "none", source="ремонт")
                n += 1
        return n

    def _pick_ctrl(self, serial: Optional[str]) -> SimulatedController:
        if serial:
            return self._ctrl(serial)
        online = [c for c in self.controllers.values()
                  if c.status == "online" and any(l.controller_serial == c.serial_number for l in self.luminaires.values())]
        if not online:
            raise HTTPException(status_code=409, detail="Немає жодного онлайн-контролера зі світильниками")
        return random.choice(online)

    def _lamps_of(self, serial: str, healthy_only: bool = True) -> List[SimulatedLuminaire]:
        items = [l for l in self.luminaires.values() if l.controller_serial == serial
                 and (not healthy_only or (l.fault == "none" and l.effective == "none"))]
        return sorted(items, key=lambda l: l.position)

    async def _run_scenario(self, payload: dict) -> dict:
        name = str(payload.get("name", ""))
        serial = payload.get("serial") or None
        duration = payload.get("duration_s")
        duration = float(duration) if duration not in (None, "", 0, "0") else None
        count = max(1, min(500, int(payload.get("count", 3))))
        affected: List[int] = []

        def fault_some(lamps: List[SimulatedLuminaire], fault: str, k: int, src: str) -> None:
            for l in random.sample(lamps, min(k, len(lamps))):
                self._set_fault(l, fault, duration, src)
                affected.append(l.luminaire_id)

        if name == "storm":
            ctrl = self._pick_ctrl(serial)
            lamps = self._lamps_of(ctrl.serial_number)
            fault_some(lamps, "overvoltage", max(1, round(len(lamps) * 0.4)), "сценарій «Гроза»")
            text = f"Гроза над {ctrl.serial_number}: перенапруга на {len(affected)} світильниках"
        elif name == "sag":
            ctrl = self._pick_ctrl(serial)
            fault_some(self._lamps_of(ctrl.serial_number), "undervoltage", 10_000, "сценарій «Просідання напруги»")
            text = f"Просідання напруги на {ctrl.serial_number}: {len(affected)} світильників"
        elif name == "phase_loss":
            ctrl = self._pick_ctrl(serial)
            phase = int(payload.get("phase") or random.choice([1, 2, 3]))
            self._set_phase(ctrl, phase, True, duration)
            affected = [l.luminaire_id for l in self._lamps_of(ctrl.serial_number, False) if l.phase == phase]
            text = f"Обрив фази L{phase} на {ctrl.serial_number}: {len(affected)} світильників без живлення"
        elif name == "short":
            ctrl = self._pick_ctrl(serial)
            fault_some(self._lamps_of(ctrl.serial_number), "short_circuit", 1, "сценарій «КЗ»")
            text = f"Коротке замикання на {ctrl.serial_number}"
        elif name == "led_mass":
            pool = [l for l in self.luminaires.values() if l.fault == "none" and l.effective == "none"
                    and (not serial or l.controller_serial == serial)]
            fault_some(pool, "led_failure", count, "сценарій «Масова відмова LED»")
            text = f"Вихід з ладу LED: {len(affected)} світильників"
        elif name == "overheat":
            ctrl = self._pick_ctrl(serial)
            fault_some(self._lamps_of(ctrl.serial_number), "overheating", min(count, 2), "сценарій «Перегрів»")
            text = f"Перегрів на {ctrl.serial_number}: {len(affected)} світильників"
        elif name == "offline":
            ctrl = self._pick_ctrl(serial)
            self._set_online(ctrl, False, duration)
            affected = [l.luminaire_id for l in self._lamps_of(ctrl.serial_number, False)]
            text = f"Контролер {ctrl.serial_number} без зв'язку"
        elif name == "walk":
            ctrl = self._pick_ctrl(serial)
            step = max(0.3, min(30.0, float(payload.get("step_s", 2.0))))
            backward = str(payload.get("direction", "forward")) == "backward"
            text = self._start_walk(ctrl, step, backward)
        elif name == "walk_stop":
            for t in list(self._walks.values()):
                t.cancel()
            text = "Пішоходів зупинено"
        elif name == "repair_all":
            n = self._repair(self.controllers.get(serial) if serial else None)
            text = f"Усе відремонтовано ({n} змін)"
        else:
            raise HTTPException(status_code=400, detail=f"Невідомий сценарій: {name}")
        self._log("scenario", text, "warn" if name not in ("repair_all", "walk_stop") else "ok", serial)
        return {"ok": True, "text": text, "affected": affected}

    def _start_walk(self, ctrl: SimulatedController, step: float, backward: bool) -> str:
        motion = sorted((s for s in self.sensors.values()
                         if s.controller_serial == ctrl.serial_number and s.sensor_type == "motion" and s.is_active),
                        key=lambda s: s.position_no, reverse=backward)
        if not motion:
            raise HTTPException(status_code=409, detail="У контролера немає датчиків руху")
        if ctrl.serial_number in self._walks:
            self._walks[ctrl.serial_number].cancel()
        direction = "backward" if backward else "forward"

        async def walk():
            try:
                for s in motion:
                    if s.sensor_id not in self.sensors or not self._ctrl_online(ctrl.serial_number):
                        break
                    self._fire_sensor(s, direction)
                    await self._broadcast({"type": "sensors", "sensors": [s.to_dict()], "walk": {
                        "serial": ctrl.serial_number, "luminaire_id": s.luminaire_id}})
                    await asyncio.sleep(step)
                self._log("sensor", f"{ctrl.serial_number}: пішохід дійшов до кінця вулиці", "ok", ctrl.serial_number)
            except asyncio.CancelledError:
                pass
            finally:
                self._walks.pop(ctrl.serial_number, None)

        self._walks[ctrl.serial_number] = asyncio.get_running_loop().create_task(walk())
        return (f"Пішохід іде вздовж {ctrl.serial_number} ({'назад' if backward else 'вперед'}), "
                f"{len(motion)} датчиків, крок {step:g} с")

    def _fire_sensor(self, s: SimulatedSensor, direction: Optional[str] = None) -> None:
        if s.sensor_type == "motion":
            s.reading_value = 1.0
        else:
            self._update_sensor_reading(s)
        s.last_update = utcnow_iso()
        self._publish_sensor(s, direction)

    def _state_data(self) -> dict:
        return {
            "version": 2,
            "saved_at": utcnow_iso(),
            "controllers": [c.to_dict() for c in self.controllers.values()],
            "luminaires": [l.to_dict() for l in self.luminaires.values()],
            "sensors": [s.to_dict() for s in self.sensors.values()],
            "next_luminaire_id": self._next_luminaire_id,
            "next_sensor_id": self._next_sensor_id,
            "settings": {"interval": self.interval, "light_mode": self.light_mode},
        }

    def _structure_hash(self) -> str:
        """Хеш «структури» (без поточних вимірів) — автозбереження лише коли щось змінилося."""
        ctrls = [(c.serial_number, c.name, c.zone, round(c.latitude, 6), round(c.longitude, 6), c.status,
                  tuple(c.lost_phases)) for c in self.controllers.values()]
        lums = [(l.luminaire_id, l.controller_serial, l.position, l.name, l.rated_power_w, round(l.latitude, 6),
                 round(l.longitude, 6), l.fault, l.target_brightness_pct) for l in self.luminaires.values()]
        sens = [(s.sensor_id, s.controller_serial, s.position_no, s.sensor_type, s.is_active, s.manual_override)
                for s in self.sensors.values()]
        raw = json.dumps([ctrls, lums, sens, self.interval, self.light_mode], ensure_ascii=False, default=str)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def _save_state(self) -> dict:
        data = self._state_data()
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE_FILE)
        self._saved_hash = self._structure_hash()
        self.saved_at = data["saved_at"]
        return {"saved": len(data["luminaires"]), "controllers": len(data["controllers"]),
                "sensors": len(data["sensors"]), "file": STATE_FILE, "saved_at": self.saved_at}

    def _load_state(self) -> None:
        if not os.path.exists(STATE_FILE):
            return
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"[STATE] помилка читання {STATE_FILE}: {e}")
            self._log("sim", f"Помилка читання {STATE_FILE}: {e}", "bad")
            return
        self.controllers.clear()
        self.luminaires.clear()
        self.sensors.clear()
        self.history.clear()
        for c in data.get("controllers", []):
            fields = {k: c[k] for k in SimulatedController.__dataclass_fields__ if k in c}
            ctrl = SimulatedController(**fields)
            self.controllers[ctrl.serial_number] = ctrl
        next_id = 1
        for l in data.get("luminaires", []):
            fields = {k: l[k] for k in SimulatedLuminaire.__dataclass_fields__ if k in l}
            lum = SimulatedLuminaire(**fields)
            if "fault" not in l:
                st = l.get("state", "normal")
                lum.fault = (_LEGACY_MODE.get(l.get("fault_mode", "none"), "overvoltage") if st == "alarm"
                             else _LEGACY_STATE.get(st, "none"))
                if st == "no_link":
                    lum.fault = "none"
            if lum.fault not in FAULTS:
                lum.fault = "none"
            self.luminaires[lum.luminaire_id] = lum
            self._refresh_state(lum)
            next_id = max(next_id, lum.luminaire_id + 1)
        self._next_luminaire_id = max(next_id, int(data.get("next_luminaire_id", 1)))
        next_sensor_id = 1
        for s in data.get("sensors", []):
            fields = {k: s[k] for k in SimulatedSensor.__dataclass_fields__ if k in s}
            sensor = SimulatedSensor(**fields)
            self.sensors[sensor.sensor_id] = sensor
            next_sensor_id = max(next_sensor_id, sensor.sensor_id + 1)
        self._next_sensor_id = max(next_sensor_id, int(data.get("next_sensor_id", 1)))
        st = data.get("settings") or {}
        if "interval" in st:
            self.interval = max(1.0, min(300.0, float(st["interval"])))
        if st.get("light_mode") in LIGHT_MODES:
            self.light_mode = st["light_mode"]
        added = self._ensure_all_sensors()
        self._saved_hash = self._structure_hash()
        self.saved_at = data.get("saved_at")
        msg = (f"Завантажено {len(self.controllers)} контролерів, {len(self.luminaires)} світильників, "
               f"{len(self.sensors)} датчиків з {STATE_FILE}" + (f" (+{added} датчиків)" if added else ""))
        print(f"[STATE] {msg}")
        self._log("sim", msg, "ok")

    @staticmethod
    def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        R = 6371000.0
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dp = math.radians(lat2 - lat1)
        dl = math.radians(lon2 - lon1)
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return 2 * R * math.asin(min(1.0, math.sqrt(a)))

    def _geocode_district(self, query: str) -> Optional[dict]:
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
            {"format": "json", "q": query, "limit": 1})
        req = urllib.request.Request(url, headers={"User-Agent": "street-lighting-simulator/2.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            results = json.loads(resp.read().decode("utf-8"))
        if not results:
            return None
        r = results[0]
        bbox = r.get("boundingbox")
        if not bbox or len(bbox) != 4:
            return None
        return {"lat": float(r["lat"]), "lon": float(r["lon"]), "south": float(bbox[0]), "north": float(bbox[1]),
                "west": float(bbox[2]), "east": float(bbox[3]), "display_name": r.get("display_name", query)}

    def _overpass_ways(self, south: float, west: float, north: float, east: float) -> List[dict]:
        q = ('[out:json][timeout:25];\n'
             f'way({south},{west},{north},{east})[highway~"^({AUTO_HIGHWAYS})$"];\n'
             "out geom;\n")
        body = urllib.parse.urlencode({"data": q}).encode("utf-8")
        last_err = None
        dead: set = set()
        for attempt in range(2):
            for url in OVERPASS_URLS:
                if url in dead:
                    continue
                req = urllib.request.Request(url, data=body, method="POST", headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "application/json",
                    "User-Agent": "street-lighting-simulator/2.0"})
                try:
                    with urllib.request.urlopen(req, timeout=60 if url in OWN_OVERPASS else 40) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                    if "elements" not in data:
                        raise ValueError(f"відповідь без elements: {str(data)[:120]}")
                    if url in OWN_OVERPASS:
                        print(f"[OVERPASS] власний ендпоінт OK: {_mask_url(url)}, доріг: {len(data['elements'])}")
                    return data["elements"]
                except urllib.error.HTTPError as e:
                    last_err = f"{_mask_url(url)}: HTTP {e.code}"
                    if e.code in (401, 403):
                        print(f"[OVERPASS] {last_err} — перевірте ключ у OVERPASS_URL")
                        dead.add(url)
                    elif e.code in (404, 405):
                        dead.add(url)
                    else:
                        print(f"[OVERPASS] {last_err}")
                except (ValueError, json.JSONDecodeError) as e:
                    last_err = f"{_mask_url(url)}: {e}"
                    dead.add(url)
                except Exception as e:
                    last_err = f"{_mask_url(url)}: {e}"
                    print(f"[OVERPASS] {last_err}")
            time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"усі дзеркала Overpass недоступні, остання помилка: {last_err}")

    def _fetch_roads(self, district: str) -> tuple[dict, List[dict]]:
        """Мережеві запити (у фоновому потоці): межі району + дороги."""
        geo = self._geocode_district(district)
        if not geo:
            raise RuntimeError(f"не знайдено район/місто: {district}")
        return geo, self._overpass_ways(geo["south"], geo["west"], geo["north"], geo["east"])

    @staticmethod
    def _sample_points(nodes: List[dict], interval_m: int):
        points = []
        if not nodes:
            return points
        prev = (nodes[0]["lat"], nodes[0]["lon"])
        points.append(prev)
        acc = 0.0
        for node in nodes[1:]:
            cur = (node["lat"], node["lon"])
            d = WebSimulator._haversine_m(prev[0], prev[1], cur[0], cur[1])
            acc += d
            while acc >= interval_m and d > 0:
                overshoot = acc - interval_m
                t = (d - overshoot) / d
                points.append((prev[0] + (cur[0] - prev[0]) * t, prev[1] + (cur[1] - prev[1]) * t))
                acc = overshoot
            prev = cur
        return points

    def _build_from_ways(self, district: str, geo: dict, ways: List[dict], interval_m: int) -> dict:
        controllers_created = luminaires_created = 0
        sensors_before = len(self.sensors)
        for idx, way in enumerate(ways):
            nodes = way.get("geometry") or []
            if len(nodes) < 2:
                continue
            road_name = (way.get("tags") or {}).get("name") or f"Дорога {idx + 1}"
            serial = self._unique_serial(f"AUTO-{ascii_serial(road_name)[:24]}-{idx + 1}")
            points = self._sample_points(nodes, interval_m)
            if not points:
                continue
            ctrl = self._new_controller(serial, f"Контролер вулиці {road_name}", district,
                                        sum(n["lat"] for n in nodes) / len(nodes),
                                        sum(n["lon"] for n in nodes) / len(nodes))
            controllers_created += 1
            for pos, (lat, lon) in enumerate(points, 1):
                self._new_luminaire(serial, pos, f"{road_name} ліч. {pos}", 100.0, lat, lon)
                luminaires_created += 1
            self._register_controller(ctrl)
        self._log("ctrl", f"Автостворення «{geo['display_name']}»: {controllers_created} контролерів, "
                          f"{luminaires_created} світильників", "ok")
        return {"controllers_created": controllers_created, "luminaires_created": luminaires_created,
                "sensors_created": len(self.sensors) - sensors_before, "district": geo["display_name"],
                "interval_m": interval_m, "roads": len(ways)}

    def _auto_create_by_roads(self, district: str, interval_m: int) -> dict:
        try:
            geo, ways = self._fetch_roads(district)
        except Exception as e:
            return {"controllers_created": 0, "luminaires_created": 0, "error": str(e)}
        return self._build_from_ways(district, geo, ways, interval_m)

    def _on_mqtt_connect(self, client, userdata, flags, rc, properties=None):
        ok = (rc == 0) if isinstance(rc, int) else not getattr(rc, "is_failure", False)
        self._threadsafe(self._mqtt_connected_cb, ok, str(rc))
        if ok:
            client.subscribe("lighting/+/ping", qos=1)
            client.subscribe("lighting/+/register_request", qos=1)
            client.subscribe("lighting/+/command", qos=1)

    def _mqtt_connected_cb(self, ok: bool, rc: str) -> None:
        self.mqtt_connected = ok
        if ok:
            print(f"[MQTT] підключено до {MQTT_HOST}:{MQTT_PORT}")
            self._log("mqtt", f"Підключено до брокера {MQTT_HOST}:{MQTT_PORT}", "ok")
            for ctrl in self.controllers.values():
                self._publish_status(ctrl, ctrl.status)
                if ctrl.status == "online":
                    self._register_controller(ctrl)
        else:
            self._log("mqtt", f"Брокер відхилив підключення: {rc}", "bad")

    def _on_mqtt_disconnect(self, client, userdata, flags=None, rc=None, properties=None):
        self._threadsafe(self._mqtt_disconnected_cb, str(rc))

    def _mqtt_disconnected_cb(self, rc: str) -> None:
        if self.mqtt_connected:
            self._log("mqtt", f"З'єднання з брокером втрачено ({rc}), перепідключення…", "bad")
        self.mqtt_connected = False

    def _threadsafe(self, fn, *args) -> None:
        if self.loop is not None and self.loop.is_running():
            self.loop.call_soon_threadsafe(fn, *args)
        else:
            fn(*args)

    def _on_mqtt_message(self, client, userdata, msg) -> None:
        self._threadsafe(self._handle_message, msg.topic, bytes(msg.payload))

    def _handle_message(self, topic: str, raw: bytes) -> None:
        parts = topic.split("/")
        if len(parts) != 3 or parts[1] not in self.controllers:
            return
        serial, kind = parts[1], parts[2]
        ctrl = self.controllers[serial]
        if kind == "command":
            self._handle_command(serial, raw)
            return
        if ctrl.status != "online":
            return
        if kind == "ping":
            try:
                ping_id = json.loads(raw.decode() or "{}").get("ping_id")
            except Exception:
                ping_id = None
            self.stats["pings"] += 1
            self._mqtt_publish(f"lighting/{serial}/pong", {"ping_id": ping_id, "serial": serial})
            self._log("ping", f"{serial}: ping → pong", serial=serial)
        elif kind == "register_request":
            self._log("register", f"{serial}: сервер просить повторну реєстрацію", serial=serial)
            self._register_controller(ctrl)

    def _handle_command(self, serial: str, raw: bytes) -> None:
        try:
            cmd = json.loads(raw.decode())
            position = int(cmd["position_no"])
            level = max(0, min(100, int(cmd["brightness_pct"])))
        except Exception:
            self._log("cmd", f"{serial}: некоректна команда {raw[:120]!r}", "bad", serial)
            return
        if self.controllers[serial].status != "online":
            return
        self.stats["commands"] += 1
        lum = next((l for l in self.luminaires.values()
                    if l.controller_serial == serial and l.position == position), None)
        status = "failed"
        if lum is not None and lum.fault != "no_link" and lum.effective != "phase_loss":
            prev = lum.current_brightness_pct
            lum.target_brightness_pct = lum.brightness_pct = lum.current_brightness_pct = level
            status = "confirmed"
            self._log("cmd", f"{serial} поз. {position}: яскравість {prev}% → {level}%", serial=serial,
                      lid=lum.luminaire_id)
            self._pending_lum_updates.add(lum.luminaire_id)
        else:
            reason = "немає світильника" if lum is None else ("немає живлення" if lum and lum.effective == "phase_loss"
                                                              else "світильник не відповідає")
            self._log("cmd", f"{serial} поз. {position}: команду {level}% не виконано ({reason})", "warn", serial,
                      lum.luminaire_id if lum else None)
        if cmd.get("command_id"):
            self.stats["acks"] += 1
            self._mqtt_publish(f"lighting/{serial}/ack", {"command_id": cmd["command_id"], "status": status})

    def _mqtt_publish(self, topic: str, payload: dict, retain: bool = False) -> bool:
        if self.mqtt_client and self.mqtt_connected:
            try:
                self.mqtt_client.publish(topic, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                         qos=1, retain=retain)
                return True
            except Exception as e:
                print(f"[MQTT] publish {topic}: {e}")
        return False

    def _publish_status(self, ctrl: SimulatedController, status: str) -> None:
        self._mqtt_publish(f"lighting/{ctrl.serial_number}/status", {"status": status, "serial": ctrl.serial_number})

    def _start_mqtt(self) -> None:
        self.mqtt_client = mqtt.Client(callback_api_version=CallbackAPIVersion.VERSION2,
                                       client_id=f"web-simulator-{os.getpid()}")
        self.mqtt_client.username_pw_set(MQTT_USER, MQTT_PASS)
        self.mqtt_client.on_connect = self._on_mqtt_connect
        self.mqtt_client.on_disconnect = self._on_mqtt_disconnect
        self.mqtt_client.on_message = self._on_mqtt_message
        self.mqtt_client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.mqtt_client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=30)
        self.mqtt_client.loop_start()
        self._log("mqtt", f"Підключення до {MQTT_HOST}:{MQTT_PORT}…")

    def _schedule_register(self, serial: str) -> None:
        if serial in self._reg_pending or self.loop is None:
            return
        self._reg_pending.add(serial)

        def go():
            self._reg_pending.discard(serial)
            ctrl = self.controllers.get(serial)
            if ctrl:
                self._register_controller(ctrl)
        self.loop.call_later(1.0, go)

    def _register_controller(self, ctrl: SimulatedController) -> bool:
        if ctrl.status != "online":
            return False
        luminaires = [{"position_no": l.position, "latitude": l.latitude, "longitude": l.longitude,
                       "rated_power_w": l.rated_power_w}
                      for l in sorted(self.luminaires.values(), key=lambda x: x.position)
                      if l.controller_serial == ctrl.serial_number]
        if not luminaires:
            return False
        sensors = [{"sensor_type": s.sensor_type, "position_no": s.position_no}
                   for s in self.sensors.values() if s.controller_serial == ctrl.serial_number and s.is_active]
        payload = {"serial_number": ctrl.serial_number, "zone": ctrl.zone[:100], "firmware_version": "sim-2.0",
                   "ip_address": None, "luminaires": luminaires, "sensors": sensors}
        if self._mqtt_publish(f"lighting/{ctrl.serial_number}/register", payload, retain=True):
            self.stats["registrations"] += 1
            self._log("register", f"{ctrl.serial_number}: реєстрація ({len(luminaires)} світильників, "
                                  f"{len(sensors)} датчиків)", serial=ctrl.serial_number)
            return True
        return False

    def _publish_sensor(self, s: SimulatedSensor, direction: Optional[str] = None) -> None:
        payload = {"sensor_id": s.sensor_id, "sensor_type": s.sensor_type, "position_no": s.position_no,
                   "reading_value": s.reading_value, "timestamp": s.last_update}
        if direction:
            payload["direction"] = direction
        if self._mqtt_publish(f"lighting/{s.controller_serial}/sensor", payload):
            self.stats["sensor"] += 1

    async def _broadcast(self, message: dict) -> None:
        dead = []
        for ws in list(self.websockets):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.websockets.discard(ws)

    def _drift_grid(self, ctrl: SimulatedController) -> None:
        ctrl.grid_v += random.gauss(0, 0.7) + (U_NOM - ctrl.grid_v) * 0.12
        ctrl.grid_v = round(max(222.0, min(238.0, ctrl.grid_v)), 1)

    def _generate_reading(self, lum: SimulatedLuminaire, now: str, dt: float = 0.0,
                          ambient: Optional[float] = None, grid_v: float = U_NOM) -> Optional[dict]:
        self._refresh_state(lum)
        eff = lum.effective
        if eff in ("offline", "no_link"):
            return None
        amb = ambient_temp_c() if ambient is None else ambient
        ratio = lum.current_brightness_pct / 100.0
        i_nom = lum.rated_power_w / (U_NOM * COS_PHI)
        v_line = grid_v - 0.12 * (lum.position - 1) + random.gauss(0, 0.6)
        expected_p = lum.rated_power_w * ratio
        cos_phi: Optional[float] = round(random.uniform(0.94, 0.97), 3) if ratio > 0 else round(random.uniform(0.45, 0.6), 2)
        heat_target = amb + 38.0 * ratio
        tau = 420.0

        if eff == "phase_loss":
            voltage = random.uniform(0.0, 6.0)
            power = 0.0
            current = 0.0
            cos_phi = None
            heat_target, tau = amb, 600.0
        elif eff == "led_failure":
            voltage = v_line
            power = expected_p * random.uniform(0.04, 0.12) + STANDBY_W
            current = power / (voltage * 0.5)
            cos_phi = round(random.uniform(0.4, 0.55), 2)
            heat_target = amb + 4.0
        elif eff == "short_circuit":
            voltage = v_line - random.uniform(12, 18)
            voltage = max(208.0, voltage)
            current = i_nom * random.uniform(2.2, 3.4)
            cos_phi = round(random.uniform(0.55, 0.7), 2)
            power = voltage * current * cos_phi
            heat_target, tau = amb + 75.0, 120.0
        elif eff == "overvoltage":
            voltage = random.uniform(259.0, 272.0)
            power = expected_p * random.uniform(1.0, 1.04) + STANDBY_W
            current = power / (voltage * (cos_phi or 0.5))
            heat_target = amb + 44.0 * max(ratio, 0.2)
        elif eff == "undervoltage":
            voltage = random.uniform(182.0, 199.0)
            power = expected_p * random.uniform(0.97, 1.01) + STANDBY_W
            current = power / (voltage * (cos_phi or 0.5))
        elif eff == "overheating":
            voltage = v_line
            power = expected_p * random.uniform(0.98, 1.03) + STANDBY_W
            current = power / (voltage * (cos_phi or 0.5))
            heat_target, tau = max(amb + 85.0, 90.0), 90.0
        else:
            voltage = v_line
            power = expected_p * random.uniform(0.975, 1.02) + STANDBY_W
            current = power / (voltage * (cos_phi or 0.5))

        k = 1.0 if dt <= 0 else 1.0 - math.exp(-dt / tau)
        temp = lum.temperature_c + (heat_target - lum.temperature_c) * k + random.gauss(0, 0.25)

        lum.voltage_v = round(max(0.0, voltage), 1)
        lum.current_a = round(max(0.0, current), 3)
        lum.power_w = round(max(0.0, power), 1)
        lum.temperature_c = round(temp, 1)
        lum.cos_phi = cos_phi
        lum.energy_wh = round(lum.energy_wh + lum.power_w * max(0.0, dt) / 3600.0, 3)
        lum.last_update = now

        hist = self.history.setdefault(lum.luminaire_id, deque(maxlen=60))
        hist.append([now, lum.voltage_v, lum.current_a, lum.power_w, lum.temperature_c, lum.current_brightness_pct])

        reading = lum.to_dict()
        reading["position_no"] = lum.position
        reading["brightness_pct"] = lum.current_brightness_pct
        reading["cos_phi"] = cos_phi
        return reading

    def _expire_timers(self) -> None:
        t = time.time()
        for ctrl in self.controllers.values():
            if ctrl.offline_until and t >= ctrl.offline_until:
                ctrl.offline_until = None
                self._set_online(ctrl, True)
            if ctrl.phase_until and t >= ctrl.phase_until:
                ctrl.phase_until = None
                for p in list(ctrl.lost_phases):
                    self._set_phase(ctrl, p, False)
        for lum in self.luminaires.values():
            if lum.fault_until and t >= lum.fault_until:
                self._set_fault(lum, "none", source="авторемонт за таймером")

    def _tick(self) -> dict:
        now_ts = time.time()
        dt = min(now_ts - self._last_tick, 600.0) if self._last_tick else self.interval
        self._last_tick = now_ts
        self.tick_no += 1
        now = utcnow_iso()
        amb = ambient_temp_c()
        readings: List[dict] = []
        sensors_out: List[dict] = []
        by_ctrl: Dict[str, List[SimulatedLuminaire]] = {}
        for l in self.luminaires.values():
            by_ctrl.setdefault(l.controller_serial, []).append(l)
        sent = sensors_sent = 0
        for ctrl in self.controllers.values():
            lamps = by_ctrl.get(ctrl.serial_number, [])
            if ctrl.status != "online":
                for lum in lamps:
                    self._refresh_state(lum)
                    readings.append(lum.to_dict())
                continue
            self._drift_grid(ctrl)
            for lum in lamps:
                if lum.current_brightness_pct != lum.target_brightness_pct:
                    diff = lum.target_brightness_pct - lum.current_brightness_pct
                    step = max(1, abs(diff) // 2)
                    lum.current_brightness_pct += step if diff > 0 else -step
                reading = self._generate_reading(lum, now, dt, amb, ctrl.grid_v)
                if reading is None:
                    readings.append(lum.to_dict())
                    continue
                if self._mqtt_publish(f"lighting/{ctrl.serial_number}/telemetry", reading):
                    sent += 1
                readings.append(reading)
            for s in self.sensors.values():
                if s.controller_serial != ctrl.serial_number or not s.is_active:
                    continue
                self._update_sensor_reading(s)
                sensors_out.append(s.to_dict())
                if s.sensor_type == "motion":
                    if s.reading_value < 1.0:
                        continue
                else:
                    last = self._light_sent.get(s.sensor_id)
                    if last and now_ts - last[0] < LIGHT_REPORT_SEC and \
                            abs(s.reading_value - last[1]) <= 0.25 * max(last[1], 10.0):
                        continue
                    self._light_sent[s.sensor_id] = (now_ts, s.reading_value)
                s.last_update = now
                self._publish_sensor(s)
                sensors_sent += 1
        self.stats["telemetry"] += sent
        self._rate.append((now_ts, sent + sensors_sent))
        if self.controllers:
            self._log("tx", f"Телеметрія №{self.tick_no}: {sent} світильників, {sensors_sent} показів датчиків"
                      + ("" if self.mqtt_connected else " — брокер недоступний, не надіслано"),
                      "info" if self.mqtt_connected else "warn")
        return {"type": "telemetry", "luminaires": readings, "sensors": sensors_out, "tick": self.tick_no}

    async def _telemetry_loop(self) -> None:
        self._kick = asyncio.Event()
        self._last_tick = 0.0
        last_status = 0.0
        last_autosave = time.time()
        while self.running:
            try:
                self._expire_timers()
                due = (time.time() - self._last_tick) >= self.interval
                if self._pending_lum_updates:
                    ids, self._pending_lum_updates = self._pending_lum_updates, set()
                    await self._broadcast({"type": "luminaires",
                                           "luminaires": [self.luminaires[i].to_dict() for i in ids if i in self.luminaires]})
                if due and (not self.paused or self._last_tick == 0.0):
                    if self.paused:
                        self._last_tick = time.time()
                    msg = self._tick()
                    await self._broadcast(msg)
                if self._log_pending:
                    items, self._log_pending = self._log_pending, []
                    await self._broadcast({"type": "log", "items": items})
                if time.time() - last_status >= 1.0:
                    last_status = time.time()
                    await self._broadcast(self._sim_status())
                if AUTOSAVE and time.time() - last_autosave >= AUTOSAVE_EVERY_SEC:
                    last_autosave = time.time()
                    if self._structure_hash() != self._saved_hash:
                        info = await asyncio.to_thread(self._save_state)
                        self._log("sim", f"Автозбереження: {info['controllers']} контролерів, {info['saved']} світильників")
            except Exception as e:
                print(f"[SIM] помилка циклу: {e!r}")
            self._kick.clear()
            try:
                await asyncio.wait_for(self._kick.wait(), timeout=0.25)
            except asyncio.TimeoutError:
                pass

    def run(self) -> None:
        self._load_state()
        self._ensure_all_sensors()
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self._start_mqtt()
        self.running = True
        self.loop.create_task(self._telemetry_loop())

        config = uvicorn.Config(self.app, host=WEB_HOST, port=WEB_PORT, log_level="warning")
        server = uvicorn.Server(config)
        print(f"[SIM] UI: http://localhost:{WEB_PORT}  ·  MQTT {MQTT_HOST}:{MQTT_PORT}  ·  стан: {STATE_FILE}")

        if OPEN_BROWSER:
            def _open_browser() -> None:
                time.sleep(2.0)
                webbrowser.open(f"http://localhost:{WEB_PORT}", new=2)
            threading.Thread(target=_open_browser, daemon=True).start()

        try:
            self.loop.run_until_complete(server.serve())
        except KeyboardInterrupt:
            pass
        finally:
            self.running = False
            if AUTOSAVE and self.controllers and self._structure_hash() != self._saved_hash:
                try:
                    self._save_state()
                    print(f"[STATE] збережено у {STATE_FILE}")
                except Exception as e:
                    print(f"[STATE] не вдалося зберегти: {e}")
            if self.mqtt_client:
                for ctrl in self.controllers.values():
                    self._publish_status(ctrl, "offline")
                time.sleep(0.3)
                self.mqtt_client.loop_stop()
                self.mqtt_client.disconnect()
            self.loop.close()


def main() -> None:
    WebSimulator().run()


if __name__ == "__main__":
    main()
