"""Unit tests for SunTracker — no HA imports, no mocking."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from adaptive_lighting_redux.sun_tracker import (
    AdaptiveValues,
    SolarEvents,
    SunConfig,
    SunTracker,
    _parabola,
)

# ── Fixtures ──────────────────────────────────────────────────────────────────


def make_events(dawn_h=4, sunrise_h=5, noon_h=12, sunset_h=20, dusk_h=21) -> SolarEvents:
    """Create solar events for a summer day at UTC."""
    base = datetime(2024, 6, 21, tzinfo=UTC)
    return SolarEvents(
        dawn=base.replace(hour=dawn_h),
        sunrise=base.replace(hour=sunrise_h),
        noon=base.replace(hour=noon_h),
        sunset=base.replace(hour=sunset_h),
        dusk=base.replace(hour=dusk_h),
    )


def make_config(**overrides) -> SunConfig:
    defaults = dict(
        min_color_temp=2700,
        max_color_temp=6500,
        min_brightness=10,
        max_brightness=100,
        sleep_color_temp=1000,
        sleep_brightness=1,
        brightness_mode="default",
    )
    defaults.update(overrides)
    return SunConfig(**defaults)


def make_tracker(**config_overrides) -> SunTracker:
    return SunTracker(make_config(**config_overrides))


def at_hour(h: float) -> datetime:
    """Datetime at given hour (float) on the test day."""
    base = datetime(2024, 6, 21, tzinfo=UTC)
    return base.replace(hour=int(h), minute=int((h % 1) * 60))


# ── SolarEvents validation ────────────────────────────────────────────────────


def test_solar_events_valid():
    events = make_events()
    assert events.sunrise < events.noon < events.sunset


def test_solar_events_invalid_order_raises():
    base = datetime(2024, 6, 21, tzinfo=UTC)
    with pytest.raises(ValueError, match="ordered"):
        SolarEvents(
            dawn=base.replace(hour=5),
            sunrise=base.replace(hour=4),  # sunrise before dawn — invalid
            noon=base.replace(hour=12),
            sunset=base.replace(hour=20),
            dusk=base.replace(hour=21),
        )


# ── SunConfig validation ──────────────────────────────────────────────────────


def test_sun_config_invalid_color_temp_order():
    with pytest.raises(ValueError, match="min_color_temp"):
        SunConfig(
            min_color_temp=6500,
            max_color_temp=2700,
            min_brightness=10,
            max_brightness=100,
            sleep_color_temp=1000,
            sleep_brightness=1,
        )


def test_sun_config_invalid_brightness_range():
    with pytest.raises(ValueError, match="brightness"):
        SunConfig(
            min_color_temp=2700,
            max_color_temp=6500,
            min_brightness=80,
            max_brightness=10,  # max < min
            sleep_color_temp=1000,
            sleep_brightness=1,
        )


# ── Sun position ──────────────────────────────────────────────────────────────


def test_sun_position_at_noon_is_one():
    tracker = make_tracker()
    events = make_events()
    result = tracker.compute(at_hour(12), events)
    assert result.sun_position == pytest.approx(1.0, abs=0.01)


def test_sun_position_at_sunrise_is_zero():
    tracker = make_tracker()
    events = make_events()
    result = tracker.compute(at_hour(5), events)
    assert result.sun_position == pytest.approx(0.0, abs=0.05)


def test_sun_position_at_sunset_is_zero():
    tracker = make_tracker()
    events = make_events()
    result = tracker.compute(at_hour(20), events)
    assert result.sun_position == pytest.approx(0.0, abs=0.05)


def test_sun_position_at_night_is_negative():
    tracker = make_tracker()
    events = make_events()
    result = tracker.compute(at_hour(2), events)
    assert result.sun_position < 0


def test_sun_position_between_dawn_and_sunrise_is_not_positive():
    """Dawn < sunrise: position in that gap must still be ≤ 0 (nighttime)."""
    tracker = make_tracker()
    events = make_events()  # dawn=4, sunrise=5
    result = tracker.compute(at_hour(4.5), events)
    assert result.sun_position <= 0.0


def test_sun_position_at_midday_is_between_zero_and_one():
    tracker = make_tracker()
    events = make_events()
    result = tracker.compute(at_hour(8), events)  # between sunrise and noon
    assert 0.0 <= result.sun_position <= 1.0


# ── Brightness ────────────────────────────────────────────────────────────────


def test_brightness_at_noon_is_max():
    tracker = make_tracker(min_brightness=10, max_brightness=100)
    events = make_events()
    result = tracker.compute(at_hour(12), events)
    assert result.brightness_pct == 100


def test_brightness_at_night_is_min_in_default_mode():
    tracker = make_tracker(min_brightness=10, max_brightness=100, brightness_mode="default")
    events = make_events()
    # Midnight (hour 0) is the nadir of the night arc → sun_pos ≈ -1 → min brightness
    result = tracker.compute(at_hour(0), events)
    assert result.brightness_pct == pytest.approx(10, abs=5)


def test_brightness_linear_mode_is_monotone():
    """Linear mode: brightness increases from night to noon."""
    tracker = make_tracker(brightness_mode="linear")
    events = make_events()
    hours = [2, 5, 8, 12]
    brightnesses = [tracker.compute(at_hour(h), events).brightness_pct for h in hours]
    assert brightnesses == sorted(brightnesses)


def test_brightness_tanh_mode_mid_is_between():
    tracker = make_tracker(min_brightness=10, max_brightness=100, brightness_mode="tanh")
    events = make_events()
    night = tracker.compute(at_hour(2), events).brightness_pct
    noon = tracker.compute(at_hour(12), events).brightness_pct
    mid = tracker.compute(at_hour(8), events).brightness_pct
    assert night < mid < noon


def test_brightness_clamped_to_range():
    tracker = make_tracker(min_brightness=30, max_brightness=80)
    events = make_events()
    for h in [0, 3, 6, 9, 12, 15, 18, 21]:
        result = tracker.compute(at_hour(h), events)
        assert 30 <= result.brightness_pct <= 80


# ── Color temperature ─────────────────────────────────────────────────────────


def test_color_temp_at_noon_is_max():
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    events = make_events()
    result = tracker.compute(at_hour(12), events)
    assert result.color_temp_kelvin == 6500


def test_color_temp_at_night_is_min():
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    events = make_events()
    result = tracker.compute(at_hour(2), events)
    assert result.color_temp_kelvin == 2700


def test_color_temp_clamped_to_range():
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    events = make_events()
    for h in range(0, 24):
        result = tracker.compute(at_hour(h), events)
        assert 2700 <= result.color_temp_kelvin <= 6500


# ── AdaptiveValues dataclass ──────────────────────────────────────────────────


def test_adaptive_values_fields():
    v = AdaptiveValues(brightness_pct=75, color_temp_kelvin=4500, sun_position=0.5)
    assert v.brightness_pct == 75
    assert v.color_temp_kelvin == 4500
    assert v.sun_position == 0.5


# ── _parabola utility ─────────────────────────────────────────────────────────


def test_parabola_vertex():
    # At t=h, should equal k
    assert _parabola(10.0, x=5.0, h=10.0, k=1.0) == pytest.approx(1.0)


def test_parabola_zero_at_x():
    # At t=x, should equal 0
    assert _parabola(5.0, x=5.0, h=10.0, k=1.0) == pytest.approx(0.0)


def test_parabola_clamped():
    # Very far from vertex — should clamp to [-1, 1]
    result = _parabola(100.0, x=0.0, h=5.0, k=1.0)
    assert -1.0 <= result <= 1.0
