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


def _pos(events: SolarEvents, h: float) -> float:
    return SunTracker.sun_position(at_hour(h), events)


def _val(tracker: SunTracker, events: SolarEvents, h: float, elevation_deg: float = 0.0) -> AdaptiveValues:
    return tracker.compute_from_position(_pos(events, h), elevation_deg)


def test_sun_position_at_noon_is_one():
    assert _pos(make_events(), 12) == pytest.approx(1.0, abs=0.01)


def test_sun_position_at_sunrise_is_zero():
    assert _pos(make_events(), 5) == pytest.approx(0.0, abs=0.05)


def test_sun_position_at_sunset_is_zero():
    assert _pos(make_events(), 20) == pytest.approx(0.0, abs=0.05)


def test_sun_position_at_night_is_negative():
    assert _pos(make_events(), 2) < 0


def test_sun_position_between_dawn_and_sunrise_is_not_positive():
    """Dawn < sunrise: position in that gap must still be <= 0 (nighttime)."""
    assert _pos(make_events(), 4.5) <= 0.0


def test_sun_position_at_midday_is_between_zero_and_one():
    pos = _pos(make_events(), 8)
    assert 0.0 <= pos <= 1.0


# ── Brightness (driven by sun_position only) ──────────────────────────────────


def test_brightness_at_noon_is_max():
    tracker = make_tracker(min_brightness=10, max_brightness=100)
    assert _val(tracker, make_events(), 12).brightness_pct == 100


def test_brightness_at_night_is_min_in_default_mode():
    tracker = make_tracker(min_brightness=10, max_brightness=100, brightness_mode="default")
    assert _val(tracker, make_events(), 0).brightness_pct == pytest.approx(10, abs=5)


def test_brightness_linear_mode_is_monotone():
    tracker = make_tracker(brightness_mode="linear")
    events = make_events()
    brightnesses = [_val(tracker, events, h).brightness_pct for h in (2, 5, 8, 12)]
    assert brightnesses == sorted(brightnesses)


def test_brightness_tanh_mode_mid_is_between():
    tracker = make_tracker(min_brightness=10, max_brightness=100, brightness_mode="tanh")
    events = make_events()
    night = _val(tracker, events, 2).brightness_pct
    noon = _val(tracker, events, 12).brightness_pct
    mid = _val(tracker, events, 8).brightness_pct
    assert night < mid < noon


def test_brightness_clamped_to_range():
    tracker = make_tracker(min_brightness=30, max_brightness=80)
    events = make_events()
    for h in (0, 3, 6, 9, 12, 15, 18, 21):
        assert 30 <= _val(tracker, events, h).brightness_pct <= 80


def test_brightness_independent_of_elevation():
    """Brightness depends on sun_position (anchors), not on true sun elevation."""
    tracker = make_tracker(brightness_mode="linear")
    events = make_events()
    pos = _pos(events, 8)
    a = tracker.compute_from_position(pos, sun_elevation_deg=-10.0).brightness_pct
    b = tracker.compute_from_position(pos, sun_elevation_deg=+45.0).brightness_pct
    assert a == b


# ── Color temperature (driven by true solar elevation only) ───────────────────


def test_color_temp_below_civil_twilight_is_min():
    """sun_elevation_deg <= -6 -> warmest (min Kelvin)."""
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    for elev in (-6.0, -10.0, -45.0):
        assert tracker.compute_from_position(0.0, elev).color_temp_kelvin == 2700


def test_color_temp_at_or_above_thirty_degrees_is_max():
    """sun_elevation_deg >= 30 -> coolest (max Kelvin)."""
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    for elev in (30.0, 45.0, 89.0):
        assert tracker.compute_from_position(0.0, elev).color_temp_kelvin == 6500


def test_color_temp_at_zero_elevation_is_one_sixth_into_range():
    """At 0 deg elevation: t = (0 - -6) / 36 = 1/6; CT ~= 2700 + 3800/6 = 3333 -> snap to 3350."""
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    assert tracker.compute_from_position(0.0, sun_elevation_deg=0.0).color_temp_kelvin == 3350


def test_color_temp_linear_in_band_and_snaps_to_50k():
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    prev = -1
    for elev in range(-6, 31):
        ct = tracker.compute_from_position(0.0, float(elev)).color_temp_kelvin
        assert ct % 50 == 0, f"CT {ct} at elev {elev} not snapped to 50K"
        assert ct >= prev, f"CT not monotone: {prev} -> {ct} at elev {elev}"
        prev = ct


def test_color_temp_independent_of_sun_position():
    """CT depends on true sun elevation, not on configured anchor sun_position."""
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    elev = 15.0
    a = tracker.compute_from_position(-0.8, elev).color_temp_kelvin
    b = tracker.compute_from_position(+0.9, elev).color_temp_kelvin
    assert a == b


def test_color_temp_clamped_to_range():
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    for elev in (-90.0, -6.0, 0.0, 15.0, 30.0, 90.0):
        ct = tracker.compute_from_position(0.0, elev).color_temp_kelvin
        assert 2700 <= ct <= 6500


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
