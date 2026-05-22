"""Unit tests for synthesize_daylight_window.

Tests cover all 4 nullability combos, ramp clamping, inverted-input guard,
and the ordering invariant effective_dawn <= effective_sunrise <= effective_sunset
<= effective_dusk.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.adaptive_lighting_redux.daylight_control import (
    DaylightLimitsConfig,
    DaylightWindow,
    _resolve_local_target,
    synthesize_daylight_window,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_NOON = datetime(2024, 6, 21, 12, 0, 0, tzinfo=UTC)

_LIMITS = DaylightLimitsConfig(
    daylight_min=timedelta(hours=4),
    daylight_max=timedelta(hours=16),
    morning_ramp_min=timedelta(minutes=30),
    morning_ramp_max=timedelta(hours=2),
    evening_ramp_min=timedelta(minutes=30),
    evening_ramp_max=timedelta(hours=2),
)


def _make(
    *,
    raw_sunrise: datetime | None,
    raw_sunset: datetime | None,
    raw_dawn: datetime | None = None,
    raw_dusk: datetime | None = None,
    solar_noon: datetime = _NOON,
    noon_elevation_deg: float = 45.0,
    limits: DaylightLimitsConfig = _LIMITS,
) -> DaylightWindow:
    return synthesize_daylight_window(
        raw_sunrise=raw_sunrise,
        raw_sunset=raw_sunset,
        raw_dawn=raw_dawn,
        raw_dusk=raw_dusk,
        solar_noon=solar_noon,
        noon_elevation_deg=noon_elevation_deg,
        limits=limits,
    )


# ---------------------------------------------------------------------------
# Test 1: Normal day — daylight duration clamped and centered on noon
# ---------------------------------------------------------------------------


def test_normal_day_daylight_centered_on_noon() -> None:
    """Daylight window is centered on solar_noon."""
    raw_sunrise = _NOON - timedelta(hours=6)
    raw_sunset = _NOON + timedelta(hours=6)
    win = _make(raw_sunrise=raw_sunrise, raw_sunset=raw_sunset)
    mid = win.effective_sunrise + (win.effective_sunset - win.effective_sunrise) / 2
    assert mid == _NOON


def test_normal_day_daylight_clamped_to_max() -> None:
    """Daylight > max is clamped to daylight_max."""
    raw_sunrise = _NOON - timedelta(hours=9)
    raw_sunset = _NOON + timedelta(hours=9)  # 18 h > 16 h max
    win = _make(raw_sunrise=raw_sunrise, raw_sunset=raw_sunset)
    assert win.effective_sunset - win.effective_sunrise == _LIMITS.daylight_max


def test_normal_day_daylight_clamped_to_min() -> None:
    """Daylight < min is clamped to daylight_min."""
    raw_sunrise = _NOON - timedelta(hours=1)
    raw_sunset = _NOON + timedelta(hours=1)  # 2 h < 4 h min
    win = _make(raw_sunrise=raw_sunrise, raw_sunset=raw_sunset)
    assert win.effective_sunset - win.effective_sunrise == _LIMITS.daylight_min


# ---------------------------------------------------------------------------
# Test 2: Polar day (both None, elevation > 0)
# ---------------------------------------------------------------------------


def test_polar_day_daylight_is_max() -> None:
    """Polar day: daylight = daylight_max, centered on noon."""
    win = _make(raw_sunrise=None, raw_sunset=None, noon_elevation_deg=5.0)
    assert win.effective_sunset - win.effective_sunrise == _LIMITS.daylight_max
    mid = win.effective_sunrise + (win.effective_sunset - win.effective_sunrise) / 2
    assert mid == _NOON


# ---------------------------------------------------------------------------
# Test 3: Polar night (both None, elevation <= 0)
# ---------------------------------------------------------------------------


def test_polar_night_daylight_is_min() -> None:
    """Polar night: daylight = daylight_min, centered on noon."""
    win = _make(raw_sunrise=None, raw_sunset=None, noon_elevation_deg=-10.0)
    assert win.effective_sunset - win.effective_sunrise == _LIMITS.daylight_min
    mid = win.effective_sunrise + (win.effective_sunset - win.effective_sunrise) / 2
    assert mid == _NOON


def test_polar_night_elevation_zero_is_polar_night() -> None:
    """Elevation exactly 0 is treated as polar night."""
    win = _make(raw_sunrise=None, raw_sunset=None, noon_elevation_deg=0.0)
    assert win.effective_sunset - win.effective_sunrise == _LIMITS.daylight_min


# ---------------------------------------------------------------------------
# Test 4: Single-event day (only one of sunrise/sunset present)
# ---------------------------------------------------------------------------


def test_single_event_only_sunrise_uses_max() -> None:
    """Only raw_sunrise present → daylight = daylight_max."""
    win = _make(raw_sunrise=_NOON - timedelta(hours=3), raw_sunset=None)
    assert win.effective_sunset - win.effective_sunrise == _LIMITS.daylight_max


def test_single_event_only_sunset_uses_max() -> None:
    """Only raw_sunset present → daylight = daylight_max."""
    win = _make(raw_sunrise=None, raw_sunset=_NOON + timedelta(hours=3))
    assert win.effective_sunset - win.effective_sunrise == _LIMITS.daylight_max


# ---------------------------------------------------------------------------
# Test 5 & 6: Morning ramp
# ---------------------------------------------------------------------------


def test_morning_ramp_from_raw_dawn_and_sunrise() -> None:
    """Morning ramp = raw_sunrise - raw_dawn, clamped."""
    raw_sunrise = _NOON - timedelta(hours=5)
    raw_dawn = raw_sunrise - timedelta(hours=1)  # 1 h ramp, within [30m, 2h]
    win = _make(
        raw_sunrise=raw_sunrise,
        raw_sunset=_NOON + timedelta(hours=5),
        raw_dawn=raw_dawn,
    )
    assert win.effective_sunrise - win.effective_dawn == timedelta(hours=1)


def test_morning_ramp_missing_dawn_uses_max() -> None:
    """Missing raw_dawn → morning ramp = morning_ramp_max."""
    raw_sunrise = _NOON - timedelta(hours=5)
    win = _make(
        raw_sunrise=raw_sunrise,
        raw_sunset=_NOON + timedelta(hours=5),
        raw_dawn=None,
    )
    assert win.effective_sunrise - win.effective_dawn == _LIMITS.morning_ramp_max


# ---------------------------------------------------------------------------
# Test 7 & 8: Evening ramp
# ---------------------------------------------------------------------------


def test_evening_ramp_from_raw_dusk_and_sunset() -> None:
    """Evening ramp = raw_dusk - raw_sunset, clamped."""
    raw_sunset = _NOON + timedelta(hours=5)
    raw_dusk = raw_sunset + timedelta(hours=1)  # 1 h ramp, within [30m, 2h]
    win = _make(
        raw_sunrise=_NOON - timedelta(hours=5),
        raw_sunset=raw_sunset,
        raw_dusk=raw_dusk,
    )
    assert win.effective_dusk - win.effective_sunset == timedelta(hours=1)


def test_evening_ramp_missing_dusk_uses_max() -> None:
    """Missing raw_dusk → evening ramp = evening_ramp_max."""
    raw_sunset = _NOON + timedelta(hours=5)
    win = _make(
        raw_sunrise=_NOON - timedelta(hours=5),
        raw_sunset=raw_sunset,
        raw_dusk=None,
    )
    assert win.effective_dusk - win.effective_sunset == _LIMITS.evening_ramp_max


# ---------------------------------------------------------------------------
# Test 9: Inverted inputs raise ValueError
# ---------------------------------------------------------------------------


def test_inverted_inputs_raise_value_error() -> None:
    """raw_sunrise > raw_sunset raises ValueError."""
    with pytest.raises(ValueError):
        _make(
            raw_sunrise=_NOON + timedelta(hours=1),
            raw_sunset=_NOON - timedelta(hours=1),
        )


# ---------------------------------------------------------------------------
# Test 10: Ordering invariant
# ---------------------------------------------------------------------------


def test_ordering_invariant_holds() -> None:
    """effective_dawn <= effective_sunrise <= effective_sunset <= effective_dusk."""
    raw_sunrise = _NOON - timedelta(hours=5)
    raw_sunset = _NOON + timedelta(hours=5)
    raw_dawn = raw_sunrise - timedelta(hours=1)
    raw_dusk = raw_sunset + timedelta(hours=1)
    win = _make(
        raw_sunrise=raw_sunrise,
        raw_sunset=raw_sunset,
        raw_dawn=raw_dawn,
        raw_dusk=raw_dusk,
    )
    assert win.effective_dawn <= win.effective_sunrise
    assert win.effective_sunrise <= win.effective_sunset
    assert win.effective_sunset <= win.effective_dusk


# ---------------------------------------------------------------------------
# _resolve_local_target: DST gap / fold handling
# ---------------------------------------------------------------------------

_BERLIN = ZoneInfo("Europe/Berlin")


def test_resolve_local_target_normal_day_returns_utc_instant() -> None:
    result = _resolve_local_target(date(2026, 6, 1), time(8, 30), _BERLIN, "morning")
    assert result is not None
    assert result.tzinfo is UTC
    # 08:30 Berlin in June is CEST (UTC+2) -> 06:30 UTC
    assert result == datetime(2026, 6, 1, 6, 30, tzinfo=UTC)


def test_resolve_local_target_spring_forward_gap_returns_none() -> None:
    # 2026-03-29: Berlin jumps 02:00 -> 03:00 CEST. 02:30 does not exist.
    result = _resolve_local_target(date(2026, 3, 29), time(2, 30), _BERLIN, "morning")
    assert result is None


def test_resolve_local_target_fall_back_fold_picks_pre_transition() -> None:
    # 2026-10-25: Berlin falls 03:00 CEST -> 02:00 CET. 02:30 is ambiguous.
    # fold=0 = pre-transition = still CEST (UTC+2) = 00:30 UTC.
    result = _resolve_local_target(date(2026, 10, 25), time(2, 30), _BERLIN, "evening")
    assert result is not None
    assert result.tzinfo is UTC
    assert result == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)
