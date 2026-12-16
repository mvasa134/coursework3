from datetime import datetime, time, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.services import dimming_engine as de

KYIV = ZoneInfo("Europe/Kyiv")
CHERNIHIV = (51.4982, 31.2893)


def rule(rid, basis, pct, start=None, end=None, offset=0):
    return SimpleNamespace(rule_id=rid, time_basis=basis, brightness_pct=pct, start_time=start, end_time=end, offset_min=offset)


NIGHT_ECO = [
    rule(1, "sunset", 100, end=time(23, 0)),
    rule(2, "fixed", 30, start=time(23, 0), end=time(5, 0)),
    rule(3, "sunrise", 100, start=time(5, 0)),
]


def local(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=KYIV).astimezone(timezone.utc)


def test_sunrise_sunset_chernihiv_reasonable():
    sr, ss = de.get_sunrise_sunset(*CHERNIHIV, datetime(2026, 6, 21, 12, tzinfo=KYIV))
    sr_l, ss_l = sr.astimezone(KYIV), ss.astimezone(KYIV)
    assert time(4, 35) <= sr_l.time() <= time(5, 10)
    assert time(21, 10) <= ss_l.time() <= time(21, 40)
    sr, ss = de.get_sunrise_sunset(*CHERNIHIV, datetime(2026, 12, 21, 12, tzinfo=KYIV))
    assert time(7, 45) <= sr.astimezone(KYIV).time() <= time(8, 20)
    assert time(15, 40) <= ss.astimezone(KYIV).time() <= time(16, 10)


@pytest.mark.parametrize("hh,mm,expected", [
    (18, 0, 100),
    (23, 30, 30),
    (3, 0, 30),
    (6, 0, 100),
])
def test_night_economy_scenario_levels(hh, mm, expected):
    now = local(2026, 12, 15, hh, mm)
    sun = de.sun_state(*CHERNIHIV, now)
    assert de.scenario_level(NIGHT_ECO, now, sun, KYIV) == expected


def plan(dark_level=60, is_dark=True, twilight=False, reason="scenario", min_pct=10):
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    sun = de.SunState(is_dark=is_dark, is_twilight=twilight, sunrise=now, sunset=now)
    return de.ZonePlan(dark_level=dark_level, sun=sun, min_pct=min_pct, safe_pct=50, reason=reason)


def test_daytime_lights_off_unless_sensor_sees_darkness():
    assert de.light_adjusted_level(plan(is_dark=False), lux=20000) == 0
    assert de.light_adjusted_level(plan(is_dark=False), lux=10) == 60


def test_night_ignores_bright_sensor_reading():
    assert de.light_adjusted_level(plan(is_dark=True), lux=5000) == 60


def test_twilight_is_smooth_between_thresholds():
    on, off = de.settings.light_sensor_on_lux, de.settings.light_sensor_off_lux
    p = plan(is_dark=True, twilight=True, dark_level=100)
    assert de.light_adjusted_level(p, lux=on) == 100
    assert de.light_adjusted_level(p, lux=off) == 0
    mid = de.light_adjusted_level(p, lux=(on + off) / 2)
    assert 40 <= mid <= 60


def test_curfew_is_constant_regardless_of_light():
    assert de.light_adjusted_level(plan(dark_level=100, is_dark=False, reason="curfew"), lux=50000) == 100


def test_ramp_limits_step_and_reaches_target():
    assert de.ramp(100, 30, 20) == 80
    assert de.ramp(40, 30, 20) == 30
    assert de.ramp(30, 100, 20) == 50


def lums(n):
    return [SimpleNamespace(luminaire_id=100 + i, position_no=i) for i in range(1, n + 1)]


def test_wave_forward_lights_next_n():
    ids = [l.position_no for l in de.wave_targets(lums(10), origin_pos=4, direction="forward", n=3)]
    assert ids == [4, 5, 6, 7]


def test_wave_backward_and_edges():
    ids = [l.position_no for l in de.wave_targets(lums(10), origin_pos=2, direction="backward", n=3)]
    assert ids == [2, 1]


def test_wave_unknown_direction_spreads_both_ways():
    ids = [l.position_no for l in de.wave_targets(lums(10), origin_pos=5, direction="both", n=2)]
    assert ids == [5, 6, 4, 7, 3]
