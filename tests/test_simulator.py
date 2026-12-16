from datetime import datetime, timedelta

import pytest

import web_simulator as ws
from app.services import fault_rules as fr

CFG = fr.FaultConfig(temperature_max_c=75.0)


def _sim_with_street(n: int = 6):
    sim = ws.WebSimulator()
    sim._generate_street({"name": "Тест", "count": n, "latitude": 50.45, "longitude": 30.52, "serial_number": "T-1"})
    lums = sorted(sim.luminaires.values(), key=lambda l: l.position)
    return sim, sim.controllers["T-1"], lums


def _sample(reading: dict, at: datetime) -> fr.Sample:
    return fr.Sample(measured_at=at, voltage_v=reading["voltage_v"], current_a=reading["current_a"],
                     power_w=reading["power_w"], brightness_pct=reading["brightness_pct"],
                     temperature_c=reading["temperature_c"])


def _classify(sim, lum, samples: int = 6, dt: float = 15.0) -> set[str]:
    """Кілька циклів телеметрії → типи несправностей за останнім вимірюванням (з історією)."""
    t0 = datetime(2026, 12, 14, 20, 0, 0)
    hist = []
    for i in range(samples):
        r = sim._generate_reading(lum, t0.isoformat(), dt, 0.0, 230.0)
        hist.insert(0, _sample(r, t0 + timedelta(seconds=dt * i)))
    info = fr.LuminaireInfo(rated_power_w=lum.rated_power_w, phase=lum.phase)
    return {f.incident_type for f in fr.classify(hist, info, CFG)}


def test_normal_has_no_findings():
    sim, _, lums = _sim_with_street()
    for lum in lums:
        assert _classify(sim, lum, samples=20) == set()


@pytest.mark.parametrize("fault,expected", [
    ("led_failure", {"led_failure"}),
    ("short_circuit", {"short_circuit"}),
    ("overvoltage", {"overvoltage"}),
    ("undervoltage", {"undervoltage"}),
    ("overheating", {"overheating"}),
])
def test_each_fault_maps_to_exactly_its_incident(fault, expected):
    sim, _, lums = _sim_with_street()
    lum = lums[0]
    sim._set_fault(lum, fault)
    assert _classify(sim, lum, samples=40) == expected


def test_voltage_fault_needs_60_seconds():
    sim, _, lums = _sim_with_street()
    sim._set_fault(lums[0], "overvoltage")
    assert _classify(sim, lums[0], samples=4, dt=15.0) == set()
    assert _classify(sim, lums[0], samples=5, dt=15.0) == {"overvoltage"}


def test_phase_loss_only_on_lost_phase():
    sim, ctrl, lums = _sim_with_street(6)
    sim._set_phase(ctrl, 2, True)
    t = datetime(2026, 12, 14, 20, 0).isoformat()
    by_phase: dict[int, list[float]] = {}
    for lum in lums:
        r = sim._generate_reading(lum, t, 15.0, 0.0, 230.0)
        by_phase.setdefault(lum.phase, []).append(r["voltage_v"])
    assert fr.find_lost_phases(by_phase, CFG) == {2}
    assert {l.position for l in lums if l.effective == "phase_loss"} == {2, 5}


def test_offline_and_silent_lamps_send_nothing():
    sim, ctrl, lums = _sim_with_street(3)
    sim._set_fault(lums[0], "no_link")
    assert sim._generate_reading(lums[0], "t") is None
    sim._set_online(ctrl, False)
    assert all(sim._generate_reading(l, "t") is None for l in lums)
    assert all(l.state == "no_link" for l in lums)


def test_timed_fault_auto_repairs(monkeypatch):
    sim, _, lums = _sim_with_street(2)
    sim._set_fault(lums[0], "short_circuit", duration_s=30)
    now = ws.time.time()
    monkeypatch.setattr(ws.time, "time", lambda: now + 31)
    sim._expire_timers()
    assert lums[0].fault == "none" and lums[0].state == "normal"
    assert any(i["kind"] == "repair" for i in sim.log)


def test_legacy_state_api_mapping():
    sim, _, lums = _sim_with_street(1)
    lum = lums[0]
    assert sim._apply_legacy(lum, {"state": "alarm", "fault_mode": "overtemp"}) == "overheating"
    assert sim._apply_legacy(lum, {"state": "alarm"}) == "overvoltage"
    assert sim._apply_legacy(lum, {"state": "broken"}) == "led_failure"
    assert sim._apply_legacy(lum, {"state": "normal"}) == "none"


def test_energy_and_thermal_inertia():
    sim, _, lums = _sim_with_street(1)
    lum = lums[0]
    lum.temperature_c = 0.0
    sim._generate_reading(lum, "t", 60.0, 0.0, 230.0)
    assert 0 < lum.temperature_c < 10
    assert lum.energy_wh == pytest.approx(lum.power_w * 60 / 3600, rel=0.01)


def test_own_overpass_url_variants_and_masking():
    import web_simulator as ws
    url = "https://api.overpass.ch/v1/ovp_ABCDEFGHIJKLMNOPQRSTUVWXYZ/"
    assert ws._overpass_candidates(url) == [url, url + "interpreter", url + "api/interpreter"]
    assert ws._overpass_candidates("https://x.org/api/interpreter") == ["https://x.org/api/interpreter"]
    assert ws._overpass_candidates("  ") == []
    masked = ws._mask_url(url)
    assert "ABCDEFGHIJKLMNOPQRSTUVWXYZ" not in masked and masked.startswith("https://api.overpass.ch/v1/ovp_ABCD")
