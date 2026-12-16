from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Optional, Sequence

SEVERITY_BY_TYPE: dict[str, str] = {
    "phase_loss": "critical",
    "short_circuit": "critical",
    "overvoltage": "high",
    "undervoltage": "high",
    "led_failure": "medium",
    "no_link": "medium",
}

FAULT_LABELS_UK: dict[str, str] = {
    "phase_loss": "Відсутність живлення у фазі",
    "short_circuit": "Коротке замикання",
    "overvoltage": "Перенапруга",
    "undervoltage": "Занижена напруга",
    "led_failure": "Вихід з ладу LED-модуля",
    "no_link": "Немає відповіді контролера",
    "overheating": "Перегрів",
    "overcurrent": "Перевищення струму",
    "overpower": "Перевищення потужності",
}


@dataclass(frozen=True)
class FaultConfig:
    """Пороги діагностики (налаштовуються: .env та таблиця Thresholds)."""

    voltage_min_v: float = 207.0
    voltage_max_v: float = 253.0
    voltage_fault_duration_sec: int = 60
    voltage_nominal_v: float = 230.0
    nominal_cos_phi: float = 0.95
    phase_loss_voltage_v: float = 50.0
    short_circuit_current_ratio: float = 1.5
    led_failure_power_ratio: float = 0.5
    led_min_brightness_pct: int = 10
    temperature_max_c: Optional[float] = None
    temperature_severity: str = "high"
    current_max_a: Optional[float] = None
    current_severity: str = "high"
    power_max_w: Optional[float] = None
    power_severity: str = "medium"


@dataclass(frozen=True)
class Sample:
    """Одне вимірювання світильника."""

    measured_at: datetime
    voltage_v: Optional[float]
    current_a: Optional[float]
    power_w: Optional[float]
    brightness_pct: Optional[int]
    temperature_c: Optional[float] = None


@dataclass(frozen=True)
class LuminaireInfo:
    rated_power_w: float
    phase: int = 1


@dataclass(frozen=True)
class Finding:
    incident_type: str
    severity: str
    measured_value: Optional[float]
    description: str


def rated_current_a(lum: LuminaireInfo, cfg: FaultConfig) -> float:
    return lum.rated_power_w / (cfg.voltage_nominal_v * cfg.nominal_cos_phi)


def is_power_absent(sample: Sample, cfg: FaultConfig) -> bool:
    return sample.voltage_v is not None and sample.voltage_v < cfg.phase_loss_voltage_v


def detect_short_circuit(sample: Sample, lum: LuminaireInfo, cfg: FaultConfig) -> Optional[Finding]:
    """КЗ: стрибок струму > 150 % номіналу."""
    if sample.current_a is None or lum.rated_power_w <= 0:
        return None
    i_nom = rated_current_a(lum, cfg)
    limit = i_nom * cfg.short_circuit_current_ratio
    if sample.current_a > limit:
        pct = sample.current_a / i_nom * 100
        return Finding(
            "short_circuit",
            SEVERITY_BY_TYPE["short_circuit"],
            sample.current_a,
            f"КЗ: струм {sample.current_a:.3f} А = {pct:.0f} % номіналу ({i_nom:.3f} А), поріг {cfg.short_circuit_current_ratio * 100:.0f} %",
        )
    return None


def detect_led_failure(sample: Sample, lum: LuminaireInfo, cfg: FaultConfig) -> Optional[Finding]:
    """LED: потужність < 50 % очікуваної при нормальній напрузі."""
    if sample.voltage_v is None or sample.power_w is None or sample.brightness_pct is None:
        return None
    if not (cfg.voltage_min_v <= sample.voltage_v <= cfg.voltage_max_v):
        return None
    if sample.brightness_pct < cfg.led_min_brightness_pct or lum.rated_power_w <= 0:
        return None
    expected = lum.rated_power_w * sample.brightness_pct / 100.0
    if sample.power_w < expected * cfg.led_failure_power_ratio:
        return Finding(
            "led_failure",
            SEVERITY_BY_TYPE["led_failure"],
            sample.power_w,
            f"Вихід з ладу LED: потужність {sample.power_w:.1f} Вт < {cfg.led_failure_power_ratio * 100:.0f} % очікуваної ({expected:.1f} Вт)",
        )
    return None


def _voltage_out_of_range(v: Optional[float], cfg: FaultConfig) -> bool:
    return v is not None and v >= cfg.phase_loss_voltage_v and not (cfg.voltage_min_v <= v <= cfg.voltage_max_v)


def voltage_fault_duration_sec(history: Sequence[Sample], cfg: FaultConfig) -> float:
    if not history or not _voltage_out_of_range(history[0].voltage_v, cfg):
        return 0.0
    oldest = history[0]
    for s in history[1:]:
        if not _voltage_out_of_range(s.voltage_v, cfg):
            break
        oldest = s
    return (history[0].measured_at - oldest.measured_at).total_seconds()


def detect_voltage_fault(history: Sequence[Sample], cfg: FaultConfig) -> Optional[Finding]:
    """Перенапруга/занижена напруга: V поза 207–253 В довше 60 с (часове згладжування)."""
    if not history:
        return None
    cur = history[0]
    if not _voltage_out_of_range(cur.voltage_v, cfg):
        return None
    duration = voltage_fault_duration_sec(history, cfg)
    if duration < cfg.voltage_fault_duration_sec:
        return None
    if cur.voltage_v > cfg.voltage_max_v:
        t, text = "overvoltage", f"Перенапруга: {cur.voltage_v:.1f} В > {cfg.voltage_max_v:.0f} В протягом {duration:.0f} с"
    else:
        t, text = "undervoltage", f"Занижена напруга: {cur.voltage_v:.1f} В < {cfg.voltage_min_v:.0f} В протягом {duration:.0f} с"
    return Finding(t, SEVERITY_BY_TYPE[t], cur.voltage_v, text)


def find_lost_phases(voltages_by_phase: Mapping[int, Sequence[float]], cfg: FaultConfig) -> set[int]:
    """Фази, де напруга ≈ 0, за умови що принаймні на одній іншій фазі напруга нормальна."""
    lost = {p for p, vs in voltages_by_phase.items() if vs and all(v < cfg.phase_loss_voltage_v for v in vs)}
    healthy = {p for p, vs in voltages_by_phase.items() if any(cfg.voltage_min_v <= v <= cfg.voltage_max_v for v in vs)}
    return lost if healthy else set()


def detect_phase_loss(sample: Sample, lum: LuminaireInfo, lost_phases: set[int] | frozenset[int]) -> Optional[Finding]:
    if lum.phase in lost_phases:
        v = sample.voltage_v if sample.voltage_v is not None else 0.0
        return Finding(
            "phase_loss",
            SEVERITY_BY_TYPE["phase_loss"],
            v,
            f"Відсутність живлення у фазі {lum.phase}: V ≈ {v:.1f} В, на інших фазах норма",
        )
    return None


def classify(
    history: Sequence[Sample],
    lum: LuminaireInfo,
    cfg: FaultConfig,
    lost_phases: set[int] | frozenset[int] = frozenset(),
) -> list[Finding]:
    if not history:
        return []
    cur = history[0]
    findings: list[Finding] = []

    pl = detect_phase_loss(cur, lum, lost_phases)
    if pl:
        findings.append(pl)
    sc = detect_short_circuit(cur, lum, cfg)
    if sc:
        findings.append(sc)
    if not pl:
        vf = detect_voltage_fault(history, cfg)
        if vf:
            findings.append(vf)
        led = detect_led_failure(cur, lum, cfg)
        if led:
            findings.append(led)

    if cfg.temperature_max_c is not None and cur.temperature_c is not None and cur.temperature_c > cfg.temperature_max_c:
        findings.append(Finding("overheating", cfg.temperature_severity, cur.temperature_c,
                                f"Перегрів: {cur.temperature_c:.1f} °C > {cfg.temperature_max_c:.1f} °C"))
    if not sc and cfg.current_max_a is not None and cur.current_a is not None and cur.current_a > cfg.current_max_a:
        findings.append(Finding("overcurrent", cfg.current_severity, cur.current_a,
                                f"Перевищення струму: {cur.current_a:.3f} А > {cfg.current_max_a:.3f} А"))
    if not sc and cfg.power_max_w is not None and cur.power_w is not None and cur.power_w > cfg.power_max_w:
        findings.append(Finding("overpower", cfg.power_severity, cur.power_w,
                                f"Перевищення потужності: {cur.power_w:.1f} Вт > {cfg.power_max_w:.1f} Вт"))
    return findings


def is_resolved(
    incident_type: str,
    sample: Sample,
    lum: LuminaireInfo,
    cfg: FaultConfig,
    lost_phases: set[int] | frozenset[int] = frozenset(),
) -> bool:
    if incident_type == "phase_loss":
        return lum.phase not in lost_phases and not is_power_absent(sample, cfg)
    if incident_type == "short_circuit":
        return detect_short_circuit(sample, lum, cfg) is None
    if incident_type in ("overvoltage", "undervoltage"):
        v = sample.voltage_v
        return v is not None and cfg.voltage_min_v <= v <= cfg.voltage_max_v
    if incident_type == "led_failure":
        return detect_led_failure(sample, lum, cfg) is None and (
            sample.brightness_pct is not None and sample.brightness_pct >= cfg.led_min_brightness_pct
        )
    if incident_type == "overheating":
        return cfg.temperature_max_c is None or sample.temperature_c is None or sample.temperature_c <= cfg.temperature_max_c
    if incident_type == "overcurrent":
        return cfg.current_max_a is None or sample.current_a is None or sample.current_a <= cfg.current_max_a
    if incident_type == "overpower":
        return cfg.power_max_w is None or sample.power_w is None or sample.power_w <= cfg.power_max_w
    if incident_type == "no_link":
        return True
    return False
