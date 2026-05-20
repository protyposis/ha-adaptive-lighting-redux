"""Unit tests for SunTracker — no HA imports, no mocking."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from adaptive_lighting_redux.daylight_control import DaylightWindow
from adaptive_lighting_redux.sun_tracker import (
    AdaptiveValues,
    CurveConfig,
    LightClamp,
    SolarEvents,
    SunTracker,
    _circadian_brightness,
    _circadian_color_temp,
    _parabola,
    clamp_adaptive_values,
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


def make_config(**overrides) -> CurveConfig:
    defaults = dict(
        min_color_temp=2700,
        max_color_temp=6500,
        min_brightness=10,
        max_brightness=100,
        sleep_color_temp=1000,
        sleep_brightness=1,
        brightness_mode="natural",
    )
    defaults.update(overrides)
    return CurveConfig(**defaults)


def make_tracker(**config_overrides) -> SunTracker:
    return SunTracker(make_config(**config_overrides))


def at_hour(h: float) -> datetime:
    """Datetime at given hour (float) on the test day."""
    base = datetime(2024, 6, 21, tzinfo=UTC)
    return base.replace(hour=int(h), minute=int((h % 1) * 60))


# ── SolarEvents validation ────────────────────────────────────────────────────


def test_solar_events_valid() -> None:
    events = make_events()
    assert events.sunrise < events.noon < events.sunset


def test_solar_events_invalid_order_raises() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    with pytest.raises(ValueError, match="ordered"):
        SolarEvents(
            dawn=base.replace(hour=5),
            sunrise=base.replace(hour=4),  # sunrise before dawn — invalid
            noon=base.replace(hour=12),
            sunset=base.replace(hour=20),
            dusk=base.replace(hour=21),
        )


# ── CurveConfig validation ──────────────────────────────────────────────────────


def test_sun_config_invalid_color_temp_order() -> None:
    with pytest.raises(ValueError, match="min_color_temp"):
        CurveConfig(
            min_color_temp=6500,
            max_color_temp=2700,
            min_brightness=10,
            max_brightness=100,
            sleep_color_temp=1000,
            sleep_brightness=1,
        )


def test_sun_config_invalid_brightness_range() -> None:
    with pytest.raises(ValueError, match="brightness"):
        CurveConfig(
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
    return tracker.compute_from_position(_pos(events, h), elevation_deg, now=at_hour(h), events=events)


def test_sun_position_at_noon_is_one() -> None:
    assert _pos(make_events(), 12) == pytest.approx(1.0, abs=0.01)


def test_sun_position_at_sunrise_is_zero() -> None:
    assert _pos(make_events(), 5) == pytest.approx(0.0, abs=0.05)


def test_sun_position_at_sunset_is_zero() -> None:
    assert _pos(make_events(), 20) == pytest.approx(0.0, abs=0.05)


def test_sun_position_at_night_is_negative() -> None:
    assert _pos(make_events(), 2) < 0


def test_sun_position_between_dawn_and_sunrise_is_not_positive() -> None:
    """Dawn < sunrise: position in that gap must still be <= 0 (nighttime)."""
    assert _pos(make_events(), 4.5) <= 0.0


def test_sun_position_at_midday_is_between_zero_and_one() -> None:
    pos = _pos(make_events(), 8)
    assert 0.0 <= pos <= 1.0


# ── Brightness (driven by sun_position only) ──────────────────────────────────


def test_brightness_at_noon_is_max() -> None:
    tracker = make_tracker(min_brightness=10, max_brightness=100)
    assert _val(tracker, make_events(), 12).brightness_pct == 100


def test_brightness_at_night_is_min_in_default_mode() -> None:
    tracker = make_tracker(min_brightness=10, max_brightness=100, brightness_mode="natural")
    assert _val(tracker, make_events(), 0).brightness_pct == pytest.approx(10, abs=5)


def test_brightness_linear_mode_is_monotone() -> None:
    tracker = make_tracker(brightness_mode="linear")
    events = make_events()
    brightnesses = [_val(tracker, events, h).brightness_pct for h in (2, 5, 8, 12)]
    assert brightnesses == sorted(brightnesses)


def test_brightness_tanh_mode_mid_is_between() -> None:
    tracker = make_tracker(min_brightness=10, max_brightness=100, brightness_mode="tanh")
    events = make_events()
    night = _val(tracker, events, 2).brightness_pct
    noon = _val(tracker, events, 12).brightness_pct
    mid = _val(tracker, events, 8).brightness_pct
    assert night < mid < noon


def test_brightness_clamped_to_range() -> None:
    tracker = make_tracker(min_brightness=30, max_brightness=80)
    events = make_events()
    for h in (0, 3, 6, 9, 12, 15, 18, 21):
        assert 30 <= _val(tracker, events, h).brightness_pct <= 80


def test_brightness_independent_of_elevation() -> None:
    """Brightness depends on sun_position (anchors), not on true sun elevation."""
    tracker = make_tracker(brightness_mode="linear")
    events = make_events()
    pos = _pos(events, 8)
    a = tracker.compute_from_position(pos, sun_elevation_deg=-10.0, now=at_hour(8), events=events).brightness_pct
    b = tracker.compute_from_position(pos, sun_elevation_deg=+45.0, now=at_hour(8), events=events).brightness_pct
    assert a == b


# ── Color temperature (driven by true solar elevation only) ───────────────────


def test_color_temp_below_civil_twilight_is_min() -> None:
    """sun_elevation_deg <= -6 -> warmest (min Kelvin)."""
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500, color_mode="elevation")
    events = make_events()
    for elev in (-6.0, -10.0, -45.0):
        assert tracker.compute_from_position(0.0, elev, now=at_hour(12), events=events).color_temp_kelvin == 2700


def test_color_temp_at_or_above_thirty_degrees_is_max() -> None:
    """sun_elevation_deg >= 30 -> coolest (max Kelvin)."""
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500, color_mode="elevation")
    events = make_events()
    for elev in (30.0, 45.0, 89.0):
        assert tracker.compute_from_position(0.0, elev, now=at_hour(12), events=events).color_temp_kelvin == 6500


def test_color_temp_at_zero_elevation_is_one_sixth_into_range() -> None:
    """At 0 deg elevation: t = (0 - -6) / 36 = 1/6; CT ~= 2700 + 3800/6 = 3333 -> snap to 3350."""
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500, color_mode="elevation")
    events = make_events()
    assert (
        tracker.compute_from_position(0.0, sun_elevation_deg=0.0, now=at_hour(12), events=events).color_temp_kelvin
        == 3350
    )


def test_color_temp_linear_in_band_and_snaps_to_50k() -> None:
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500, color_mode="elevation")
    events = make_events()
    prev = -1
    for elev in range(-6, 31):
        ct = tracker.compute_from_position(0.0, float(elev), now=at_hour(12), events=events).color_temp_kelvin
        assert ct % 50 == 0, f"CT {ct} at elev {elev} not snapped to 50K"
        assert ct >= prev, f"CT not monotone: {prev} -> {ct} at elev {elev}"
        prev = ct


def test_color_temp_independent_of_sun_position() -> None:
    """CT depends on true sun elevation, not on configured anchor sun_position."""
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500, color_mode="elevation")
    events = make_events()
    elev = 15.0
    a = tracker.compute_from_position(-0.8, elev, now=at_hour(12), events=events).color_temp_kelvin
    b = tracker.compute_from_position(+0.9, elev, now=at_hour(12), events=events).color_temp_kelvin
    assert a == b


def test_color_temp_clamped_to_range() -> None:
    tracker = make_tracker(min_color_temp=2700, max_color_temp=6500)
    events = make_events()
    for elev in (-90.0, -6.0, 0.0, 15.0, 30.0, 90.0):
        ct = tracker.compute_from_position(0.0, elev, now=at_hour(12), events=events).color_temp_kelvin
        assert 2700 <= ct <= 6500


# ── AdaptiveValues dataclass ──────────────────────────────────────────────────


def test_adaptive_values_fields() -> None:
    v = AdaptiveValues(brightness_pct=75, color_temp_kelvin=4500, sun_position=0.5)
    assert v.brightness_pct == 75
    assert v.color_temp_kelvin == 4500
    assert v.sun_position == 0.5


# ── _parabola utility ─────────────────────────────────────────────────────────


def test_parabola_vertex() -> None:
    # At t=h, should equal k
    assert _parabola(10.0, x=5.0, h=10.0, k=1.0) == pytest.approx(1.0)


def test_parabola_zero_at_x() -> None:
    # At t=x, should equal 0
    assert _parabola(5.0, x=5.0, h=10.0, k=1.0) == pytest.approx(0.0)


def test_parabola_clamped() -> None:
    # Very far from vertex — should clamp to [-1, 1]
    result = _parabola(100.0, x=0.0, h=5.0, k=1.0)
    assert -1.0 <= result <= 1.0


# ── Circadian brightness mode ─────────────────────────────────────────────────


def make_circadian_events(
    morning_start_h: float = 4.5,
    morning_end_h: float = 5.0,
    evening_start_h: float = 20.0,
    evening_end_h: float = 21.0,
) -> SolarEvents:
    """SolarEvents with circadian ramp windows populated."""
    base = datetime(2024, 6, 21, tzinfo=UTC)
    return SolarEvents(
        dawn=base.replace(hour=4),
        sunrise=base.replace(hour=5),
        noon=base.replace(hour=12),
        sunset=base.replace(hour=20),
        dusk=base.replace(hour=21),
        morning_ramp_start=at_hour(morning_start_h),
        morning_ramp_end=at_hour(morning_end_h),
        evening_ramp_start=at_hour(evening_start_h),
        evening_ramp_end=at_hour(evening_end_h),
    )


def _circadian_b(events: SolarEvents, h: float, bmin: int = 10, bmax: int = 100) -> int:
    tracker = make_tracker(min_brightness=bmin, max_brightness=bmax, brightness_mode="circadian")
    return tracker.compute_from_position(0.0, sun_elevation_deg=0.0, now=at_hour(h), events=events).brightness_pct


def test_circadian_night_before_morning_ramp_is_min() -> None:
    assert _circadian_b(make_circadian_events(), 2.0) == 10


def test_circadian_at_morning_ramp_start_is_min() -> None:
    assert _circadian_b(make_circadian_events(), 4.5) == 10


def test_circadian_morning_ramp_midpoint_is_halfway() -> None:
    # 30-minute ramp 4:30→5:00; midpoint 4:45 = at_hour(4.75). smoothstep(0.5)=0.5 -> 55
    assert _circadian_b(make_circadian_events(), 4.75) == 55


def test_circadian_at_morning_ramp_end_is_max() -> None:
    assert _circadian_b(make_circadian_events(), 5.0) == 100


def test_circadian_day_plateau_is_max() -> None:
    for h in (6.0, 9.0, 12.0, 15.0, 19.0):
        assert _circadian_b(make_circadian_events(), h) == 100


def test_circadian_at_evening_ramp_start_is_max() -> None:
    assert _circadian_b(make_circadian_events(), 20.0) == 100


def test_circadian_evening_ramp_midpoint_is_halfway() -> None:
    # 60-minute ramp 20:00→21:00; midpoint 20:30 = at_hour(20.5). smoothstep(0.5)=0.5 -> 55
    assert _circadian_b(make_circadian_events(), 20.5) == 55


def test_circadian_at_evening_ramp_end_is_min() -> None:
    assert _circadian_b(make_circadian_events(), 21.0) == 10


def test_circadian_night_after_evening_ramp_is_min() -> None:
    assert _circadian_b(make_circadian_events(), 23.0) == 10


def test_circadian_missing_ramp_fields_falls_back_to_flat() -> None:
    """Without ramp fields, behaves as flat bmax during [sunrise, sunset], bmin otherwise."""
    events = make_events()
    tracker = make_tracker(min_brightness=10, max_brightness=100, brightness_mode="circadian")
    assert tracker.compute_from_position(0.0, 0.0, now=at_hour(2), events=events).brightness_pct == 10
    assert tracker.compute_from_position(0.0, 0.0, now=at_hour(12), events=events).brightness_pct == 100
    assert tracker.compute_from_position(0.0, 0.0, now=at_hour(22), events=events).brightness_pct == 10


def test_circadian_morning_ramp_is_monotone_increasing() -> None:
    events = make_circadian_events()
    samples = [_circadian_b(events, h) for h in (4.6, 4.7, 4.8, 4.9)]
    assert samples == sorted(samples)


def test_circadian_evening_ramp_is_monotone_decreasing() -> None:
    events = make_circadian_events()
    samples = [_circadian_b(events, h) for h in (20.2, 20.4, 20.6, 20.8)]
    assert samples == sorted(samples, reverse=True)


# ── Polar day (sunrise=None, sunset=None) ─────────────────────────────────────


def test_solar_events_polar_day_construction() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    events = SolarEvents(
        dawn=base.replace(hour=0),
        noon=base.replace(hour=12),
        dusk=base.replace(hour=23),
    )
    assert events.sunrise is None
    assert events.sunset is None


def test_solar_events_polar_day_ordering_validation_skips_none() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    events = SolarEvents(
        dawn=base.replace(hour=0),
        noon=base.replace(hour=12),
        dusk=base.replace(hour=23),
        sunrise=None,
        sunset=None,
    )
    assert events.sunrise is None
    assert events.sunset is None


def test_solar_events_polar_day_invalid_order_raises() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    with pytest.raises(ValueError):
        SolarEvents(
            dawn=base.replace(hour=10),
            noon=base.replace(hour=12),
            dusk=base.replace(hour=8),
        )


def test_sun_position_polar_day_returns_none_without_daylight_window() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    events = SolarEvents(
        dawn=base.replace(hour=0),
        noon=base.replace(hour=12),
        dusk=base.replace(hour=23),
    )
    assert SunTracker.sun_position(base.replace(hour=6), events) is None


def test_solar_events_raw_sunrise_sunset_stored_verbatim() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    raw_sr = base.replace(hour=5, minute=30)
    raw_ss = base.replace(hour=19, minute=45)
    events = SolarEvents(
        dawn=base.replace(hour=4),
        noon=base.replace(hour=12),
        dusk=base.replace(hour=21),
        sunrise=base.replace(hour=5),
        sunset=base.replace(hour=20),
        raw_sunrise=raw_sr,
        raw_sunset=raw_ss,
    )
    assert events.raw_sunrise == raw_sr
    assert events.raw_sunset == raw_ss


def test_solar_events_raw_sunrise_sunset_default_none() -> None:
    events = make_events()
    assert events.raw_sunrise is None
    assert events.raw_sunset is None


def test_sun_position_returns_none_when_events_is_none() -> None:
    assert SunTracker.sun_position(at_hour(12), None) is None


def test_compute_brightness_binary_fallback_positive_elevation_returns_max() -> None:
    cfg = make_config(min_brightness=10, max_brightness=100)
    result = SunTracker._compute_brightness(None, cfg, at_hour(12), None, 5.0)
    assert result == 100


def test_compute_brightness_binary_fallback_negative_elevation_returns_min() -> None:
    cfg = make_config(min_brightness=10, max_brightness=100)
    result = SunTracker._compute_brightness(None, cfg, at_hour(0), None, -10.0)
    assert result == 10


def test_compute_brightness_binary_fallback_zero_elevation_returns_max() -> None:
    cfg = make_config(min_brightness=10, max_brightness=100)
    result = SunTracker._compute_brightness(None, cfg, at_hour(6), None, 0.0)
    assert result == 100


# ── DaylightWindow fallback ───────────────────────────────────────────────────


def make_daylight_window(
    sunrise_h: float = 6.0,
    sunset_h: float = 20.0,
) -> DaylightWindow:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    eff_sunrise = base.replace(hour=int(sunrise_h), minute=int((sunrise_h % 1) * 60))
    eff_sunset = base.replace(hour=int(sunset_h), minute=int((sunset_h % 1) * 60))
    half_ramp = timedelta(hours=1)
    return DaylightWindow(
        effective_dawn=eff_sunrise - half_ramp,
        effective_sunrise=eff_sunrise,
        effective_sunset=eff_sunset,
        effective_dusk=eff_sunset + half_ramp,
    )


def test_sun_position_uses_daylight_window_when_events_is_none() -> None:
    dw = make_daylight_window(sunrise_h=6.0, sunset_h=20.0)
    pos = SunTracker.sun_position(at_hour(13), None, dw)
    assert pos is not None
    assert pos > 0.0


def test_sun_position_daylight_window_at_noon_is_near_one() -> None:
    dw = make_daylight_window(sunrise_h=6.0, sunset_h=20.0)
    noon = at_hour(13.0)
    pos = SunTracker.sun_position(noon, None, dw)
    assert pos is not None
    assert pos == pytest.approx(1.0, abs=0.05)


def test_sun_position_daylight_window_at_effective_sunrise_is_near_zero() -> None:
    dw = make_daylight_window(sunrise_h=6.0, sunset_h=20.0)
    pos = SunTracker.sun_position(at_hour(6.0), None, dw)
    assert pos is not None
    assert pos == pytest.approx(0.0, abs=0.05)


def test_sun_position_daylight_window_at_night_is_negative() -> None:
    dw = make_daylight_window(sunrise_h=6.0, sunset_h=20.0)
    pos = SunTracker.sun_position(at_hour(2.0), None, dw)
    assert pos is not None
    assert pos < 0.0


def test_sun_position_uses_daylight_window_when_events_has_no_sunrise_sunset() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    events = SolarEvents(
        dawn=base.replace(hour=0),
        noon=base.replace(hour=12),
        dusk=base.replace(hour=23),
    )
    dw = make_daylight_window(sunrise_h=6.0, sunset_h=20.0)
    pos = SunTracker.sun_position(at_hour(12.0), events, dw)
    assert pos is not None
    assert pos > 0.9


def test_sun_position_uses_events_noon_when_events_has_no_sunrise_sunset() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    events = SolarEvents(
        dawn=base.replace(hour=0),
        noon=base.replace(hour=12),
        dusk=base.replace(hour=23),
    )
    dw = make_daylight_window(sunrise_h=6.0, sunset_h=20.0)
    pos_at_noon = SunTracker.sun_position(base.replace(hour=12), events, dw)
    assert pos_at_noon is not None
    assert pos_at_noon == pytest.approx(1.0, abs=0.05)


def test_sun_position_returns_none_when_both_events_and_daylight_window_none() -> None:
    assert SunTracker.sun_position(at_hour(12), None, None) is None


# ── _circadian_color_temp ─────────────────────────────────────────────────────


def make_events_with_ramps(
    dawn_h: float = 4,
    sunrise_h: float = 5,
    noon_h: float = 12,
    sunset_h: float = 20,
    dusk_h: float = 21,
) -> SolarEvents:
    base = datetime(2024, 6, 21, tzinfo=UTC)

    def h(hour: float) -> datetime:
        return base + timedelta(hours=hour)

    return SolarEvents(
        dawn=h(dawn_h),
        sunrise=h(sunrise_h),
        noon=h(noon_h),
        sunset=h(sunset_h),
        dusk=h(dusk_h),
        morning_ramp_start=h(dawn_h),
        morning_ramp_end=h(sunrise_h),
        evening_ramp_start=h(sunset_h),
        evening_ramp_end=h(dusk_h),
    )


def make_ct_config(min_ct: int = 2700, max_ct: int = 6500) -> CurveConfig:
    return make_config(min_color_temp=min_ct, max_color_temp=max_ct)


def test_circadian_ct_before_dawn_returns_min() -> None:
    events = make_events_with_ramps()
    cfg = make_ct_config()
    result = _circadian_color_temp(at_hour(2), events, cfg)
    assert result == cfg.min_color_temp


def test_circadian_ct_after_dusk_returns_min() -> None:
    events = make_events_with_ramps()
    cfg = make_ct_config()
    result = _circadian_color_temp(at_hour(22), events, cfg)
    assert result == cfg.min_color_temp


def test_circadian_ct_at_midday_returns_max() -> None:
    events = make_events_with_ramps()
    cfg = make_ct_config()
    result = _circadian_color_temp(at_hour(12), events, cfg)
    assert result == cfg.max_color_temp


def test_circadian_ct_morning_ramp_midpoint_is_interpolated() -> None:
    events = make_events_with_ramps(dawn_h=4, sunrise_h=6)
    cfg = make_ct_config(min_ct=2000, max_ct=6000)
    result = _circadian_color_temp(at_hour(5), events, cfg)
    # Linear at t=0.5: 2000 + (6000-2000)*0.5 = 4000
    assert result == pytest.approx(4000, abs=50)


def test_circadian_ct_evening_ramp_midpoint_is_interpolated() -> None:
    events = make_events_with_ramps(sunset_h=20, dusk_h=22)
    cfg = make_ct_config(min_ct=2000, max_ct=6000)
    result = _circadian_color_temp(at_hour(21), events, cfg)
    # Linear at t=0.5: 6000 - (6000-2000)*0.5 = 4000
    assert result == pytest.approx(4000, abs=50)


def test_circadian_ct_polar_fallback_during_day_returns_max() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    events = SolarEvents(
        dawn=base.replace(hour=4),
        sunrise=base.replace(hour=5),
        noon=base.replace(hour=12),
        sunset=base.replace(hour=20),
        dusk=base.replace(hour=21),
    )
    cfg = make_ct_config()
    result = _circadian_color_temp(at_hour(12), events, cfg)
    assert result == cfg.max_color_temp


def test_circadian_ct_polar_fallback_at_night_returns_min() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    events = SolarEvents(
        dawn=base.replace(hour=4),
        sunrise=base.replace(hour=5),
        noon=base.replace(hour=12),
        sunset=base.replace(hour=20),
        dusk=base.replace(hour=21),
    )
    cfg = make_ct_config()
    result = _circadian_color_temp(at_hour(2), events, cfg)
    assert result == cfg.min_color_temp


def test_circadian_ct_zero_duration_morning_ramp_returns_max() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    same_time = base.replace(hour=5)
    events = SolarEvents(
        dawn=base.replace(hour=4),
        sunrise=base.replace(hour=5),
        noon=base.replace(hour=12),
        sunset=base.replace(hour=20),
        dusk=base.replace(hour=21),
        morning_ramp_start=same_time,
        morning_ramp_end=same_time,
        evening_ramp_start=base.replace(hour=20),
        evening_ramp_end=base.replace(hour=21),
    )
    cfg = make_ct_config()
    result = _circadian_color_temp(same_time, events, cfg)
    assert result == cfg.max_color_temp


def test_circadian_ct_zero_duration_evening_ramp_returns_min() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    same_time = base.replace(hour=20)
    events = SolarEvents(
        dawn=base.replace(hour=4),
        sunrise=base.replace(hour=5),
        noon=base.replace(hour=12),
        sunset=base.replace(hour=20),
        dusk=base.replace(hour=21),
        morning_ramp_start=base.replace(hour=4),
        morning_ramp_end=base.replace(hour=5),
        evening_ramp_start=same_time,
        evening_ramp_end=same_time,
    )
    cfg = make_ct_config()
    result = _circadian_color_temp(same_time, events, cfg)
    assert result == cfg.min_color_temp


def test_compute_from_position_elevation_mode_uses_elevation() -> None:
    tracker = SunTracker(make_config(color_mode="elevation"))
    events = make_events_with_ramps()
    result = tracker.compute_from_position(1.0, 35.0, now=at_hour(12), events=events)
    assert result.color_temp_kelvin == make_config().max_color_temp


def test_compute_from_position_circadian_mode_uses_circadian() -> None:
    tracker = SunTracker(make_config(color_mode="circadian"))
    events = make_events_with_ramps()
    result = tracker.compute_from_position(1.0, 0.0, now=at_hour(12), events=events)
    assert result.color_temp_kelvin == make_config().max_color_temp


def test_compute_from_position_circadian_mode_no_events_falls_back_to_elevation() -> None:
    tracker = SunTracker(make_config(color_mode="circadian"))
    result = tracker.compute_from_position(1.0, 35.0, now=at_hour(12), events=None)
    assert result.color_temp_kelvin == make_config().max_color_temp


# ── clamp_adaptive_values ─────────────────────────────────────────────────────

_BASE = AdaptiveValues(brightness_pct=50, color_temp_kelvin=4000, sun_position=0.5)


def test_clamp_all_none_returns_same_object() -> None:
    result = clamp_adaptive_values(_BASE, LightClamp())
    assert result is _BASE


def test_clamp_min_brightness_clamps_up() -> None:
    result = clamp_adaptive_values(_BASE, LightClamp(min_brightness=70))
    assert result.brightness_pct == 70
    assert result.color_temp_kelvin == 4000
    assert result.sun_position == 0.5


def test_clamp_max_brightness_clamps_down() -> None:
    result = clamp_adaptive_values(_BASE, LightClamp(max_brightness=30))
    assert result.brightness_pct == 30


def test_clamp_min_color_temp_clamps_up() -> None:
    result = clamp_adaptive_values(_BASE, LightClamp(min_color_temp=5000))
    assert result.color_temp_kelvin == 5000
    assert result.brightness_pct == 50


def test_clamp_max_color_temp_clamps_down() -> None:
    result = clamp_adaptive_values(_BASE, LightClamp(max_color_temp=3000))
    assert result.color_temp_kelvin == 3000


def test_clamp_multiple_overrides_applied_together() -> None:
    result = clamp_adaptive_values(_BASE, LightClamp(min_brightness=60, max_color_temp=3500))
    assert result.brightness_pct == 60
    assert result.color_temp_kelvin == 3500
    assert result.sun_position == 0.5


def test_clamp_sun_position_always_unchanged() -> None:
    v = AdaptiveValues(brightness_pct=20, color_temp_kelvin=2000, sun_position=-0.8)
    result = clamp_adaptive_values(v, LightClamp(min_brightness=80, min_color_temp=6000))
    assert result.sun_position == -0.8


def test_clamp_no_change_when_values_already_within_bounds_returns_same_object() -> None:
    result = clamp_adaptive_values(
        _BASE, LightClamp(min_brightness=10, max_brightness=90, min_color_temp=2000, max_color_temp=6000)
    )
    assert result is _BASE


# ── DaylightWindow is authoritative for sun_position ─────────────────────────


def test_sun_position_prefers_daylight_window_over_events_sunrise_sunset() -> None:
    events = make_events(dawn_h=4, sunrise_h=5, noon_h=12, sunset_h=20, dusk_h=21)
    dw = make_daylight_window(sunrise_h=7.0, sunset_h=18.0)
    pos_with_dw = SunTracker.sun_position(at_hour(6), events, dw)
    pos_without_dw = SunTracker.sun_position(at_hour(6), events)
    assert pos_with_dw is not None
    assert pos_without_dw is not None
    assert pos_with_dw < 0
    assert pos_without_dw > 0


def test_sun_position_daylight_window_uses_events_noon_when_available() -> None:
    events = make_events(dawn_h=4, sunrise_h=5, noon_h=12, sunset_h=20, dusk_h=21)
    dw = make_daylight_window(sunrise_h=6.0, sunset_h=20.0)
    pos = SunTracker.sun_position(at_hour(12), events, dw)
    assert pos is not None
    assert pos == pytest.approx(1.0, abs=0.05)


# ── DaylightWindow is authoritative for circadian brightness ──────────────────


def test_circadian_brightness_uses_daylight_window_ramps_over_events_ramps() -> None:
    events = make_circadian_events(morning_start_h=4.5, morning_end_h=5.0, evening_start_h=20.0, evening_end_h=21.0)
    dw = make_daylight_window(sunrise_h=8.0, sunset_h=16.0)
    result_with_dw = _circadian_brightness(at_hour(6.0), events, 10, 100, dw)
    result_without_dw = _circadian_brightness(at_hour(6.0), events, 10, 100)
    assert result_with_dw == 10.0
    assert result_without_dw == 100.0


def test_circadian_brightness_daylight_window_ramp_midpoint() -> None:
    dawn_h = 7.0
    dusk_h = 17.0
    base = datetime(2024, 6, 21, tzinfo=UTC)
    dw2 = DaylightWindow(
        effective_dawn=base.replace(hour=int(dawn_h)),
        effective_sunrise=base.replace(hour=8),
        effective_sunset=base.replace(hour=16),
        effective_dusk=base.replace(hour=int(dusk_h)),
    )
    result = _circadian_brightness(at_hour(7.5), None, 10, 100, dw2)
    assert 10 < result < 100


def test_compute_from_position_circadian_uses_daylight_window_brightness() -> None:
    tracker = make_tracker(brightness_mode="circadian", min_brightness=10, max_brightness=100)
    events = make_circadian_events(morning_start_h=4.5, morning_end_h=5.0, evening_start_h=20.0, evening_end_h=21.0)
    dw = make_daylight_window(sunrise_h=8.0, sunset_h=16.0)
    result_with_dw = tracker.compute_from_position(0.5, 0.0, now=at_hour(6.0), events=events, daylight_window=dw)
    result_without_dw = tracker.compute_from_position(0.5, 0.0, now=at_hour(6.0), events=events)
    assert result_with_dw.brightness_pct != result_without_dw.brightness_pct


# ── DaylightWindow is authoritative for circadian color temp ──────────────────


def test_circadian_ct_uses_daylight_window_ramps_over_events_ramps() -> None:
    events = make_events_with_ramps(dawn_h=4, sunrise_h=5, noon_h=12, sunset_h=20, dusk_h=21)
    base = datetime(2024, 6, 21, tzinfo=UTC)
    dw = DaylightWindow(
        effective_dawn=base.replace(hour=7),
        effective_sunrise=base.replace(hour=8),
        effective_sunset=base.replace(hour=16),
        effective_dusk=base.replace(hour=17),
    )
    cfg = make_ct_config()
    result_with_dw = _circadian_color_temp(at_hour(6.0), events, cfg, dw)
    result_without_dw = _circadian_color_temp(at_hour(6.0), events, cfg)
    assert result_with_dw == cfg.min_color_temp
    assert result_without_dw == cfg.max_color_temp


def test_circadian_ct_daylight_window_ramp_midpoint() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    dw = DaylightWindow(
        effective_dawn=base.replace(hour=6),
        effective_sunrise=base.replace(hour=8),
        effective_sunset=base.replace(hour=16),
        effective_dusk=base.replace(hour=18),
    )
    cfg = make_ct_config(min_ct=2000, max_ct=6000)
    result = _circadian_color_temp(at_hour(7), None, cfg, dw)
    assert result == pytest.approx(4000, abs=50)


def test_compute_from_position_circadian_uses_daylight_window_ct() -> None:
    tracker = make_tracker(color_mode="circadian")
    events = make_events_with_ramps(dawn_h=4, sunrise_h=5, noon_h=12, sunset_h=20, dusk_h=21)
    base = datetime(2024, 6, 21, tzinfo=UTC)
    dw = DaylightWindow(
        effective_dawn=base.replace(hour=7),
        effective_sunrise=base.replace(hour=8),
        effective_sunset=base.replace(hour=16),
        effective_dusk=base.replace(hour=17),
    )
    result_with_dw = tracker.compute_from_position(0.5, 0.0, now=at_hour(6.0), events=events, daylight_window=dw)
    result_without_dw = tracker.compute_from_position(0.5, 0.0, now=at_hour(6.0), events=events)
    assert result_with_dw.color_temp_kelvin != result_without_dw.color_temp_kelvin
