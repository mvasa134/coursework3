from datetime import datetime, timedelta

from app.services.fault_rules import (
    FaultConfig, LuminaireInfo, Sample, classify, detect_led_failure, detect_short_circuit,
    detect_voltage_fault, find_lost_phases, is_resolved, rated_current_a,
)

CFG = FaultConfig()
LUM = LuminaireInfo(rated_power_w=100.0, phase=1)
T0 = datetime(2026, 12, 1, 20, 0, 0)


def s(v=230.0, i=None, p=None, b=100, t=T0, temp=None):
    if i is None:
        i = rated_current_a(LUM, CFG) * b / 100
    if p is None:
        p = LUM.rated_power_w * b / 100
    return Sample(measured_at=t, voltage_v=v, current_a=i, power_w=p, brightness_pct=b, temperature_c=temp)


def types(findings):
    return {f.incident_type for f in findings}


def test_normal_sample_has_no_findings():
    assert classify([s()], LUM, CFG) == []


def test_short_circuit_above_150_percent_is_critical():
    i_nom = rated_current_a(LUM, CFG)
    assert detect_short_circuit(s(i=i_nom * 1.49), LUM, CFG) is None
    f = detect_short_circuit(s(i=i_nom * 1.6), LUM, CFG)
    assert f and f.incident_type == "short_circuit" and f.severity == "critical"


def test_led_failure_below_half_of_expected_power_is_medium():
    f = detect_led_failure(s(p=40.0, b=100), LUM, CFG)
    assert f and f.incident_type == "led_failure" and f.severity == "medium"
    assert detect_led_failure(s(p=60.0, b=100), LUM, CFG) is None


def test_led_failure_not_judged_at_very_low_brightness():
    assert detect_led_failure(s(p=0.1, b=5), LUM, CFG) is None


def test_overvoltage_needs_more_than_60_seconds():
    short = [s(v=260, t=T0 + timedelta(seconds=45)), s(v=260, t=T0)]
    assert detect_voltage_fault(short, CFG) is None
    long = [s(v=260, t=T0 + timedelta(seconds=75)), s(v=258, t=T0 + timedelta(seconds=30)), s(v=259, t=T0)]
    f = detect_voltage_fault(long, CFG)
    assert f and f.incident_type == "overvoltage" and f.severity == "high"


def test_undervoltage_boundaries_207_253_are_normal():
    hist = [s(v=207, t=T0 + timedelta(seconds=120)), s(v=253, t=T0)]
    assert detect_voltage_fault(hist, CFG) is None
    hist = [s(v=200, t=T0 + timedelta(seconds=120)), s(v=201, t=T0)]
    f = detect_voltage_fault(hist, CFG)
    assert f and f.incident_type == "undervoltage"


def test_phase_loss_only_when_other_phase_is_healthy():
    assert find_lost_phases({1: [0.0, 2.0], 2: [230.0], 3: [229.0]}, CFG) == {1}
    assert find_lost_phases({1: [0.0], 2: [0.0], 3: [0.0]}, CFG) == set()


def test_phase_loss_is_critical_and_suppresses_voltage_and_led_rules():
    hist = [s(v=0.0, i=0.0, p=0.0, t=T0 + timedelta(seconds=120)), s(v=0.0, i=0.0, p=0.0, t=T0)]
    found = classify(hist, LUM, CFG, lost_phases={1})
    assert types(found) == {"phase_loss"}
    assert found[0].severity == "critical"


def test_auto_resolve_conditions():
    i_nom = rated_current_a(LUM, CFG)
    assert not is_resolved("short_circuit", s(i=i_nom * 2), LUM, CFG)
    assert is_resolved("short_circuit", s(), LUM, CFG)
    assert is_resolved("overvoltage", s(v=240), LUM, CFG)
    assert not is_resolved("overvoltage", s(v=255), LUM, CFG)
    assert not is_resolved("phase_loss", s(v=0.0), LUM, CFG, lost_phases={1})
