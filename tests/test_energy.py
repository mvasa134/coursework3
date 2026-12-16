import pytest

from app.services.energy_calculator import compute_zone_energy, savings_percent


def test_baseline_is_rated_power_over_on_time():
    actual, baseline = compute_zone_energy({1: 100.0, 2: 100.0}, {1: (600.0, 36000), 2: (700.0, 36000)})
    assert actual == pytest.approx(1.3)
    assert baseline == pytest.approx(2.0)
    assert savings_percent(actual, baseline) == pytest.approx(35.0)


def test_luminaire_without_data_adds_nothing():
    actual, baseline = compute_zone_energy({1: 100.0, 2: 50.0}, {1: (500.0, 36000)})
    assert (actual, baseline) == (pytest.approx(0.5), pytest.approx(1.0))


def test_zero_baseline_gives_zero_percent():
    assert savings_percent(0.0, 0.0) == 0.0
