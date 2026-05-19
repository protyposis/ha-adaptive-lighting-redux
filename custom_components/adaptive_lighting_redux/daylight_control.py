"""Pure-Python daylight window synthesis. No HA imports, no logging."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class DaylightLimitsConfig:
    daylight_min: timedelta
    daylight_max: timedelta
    morning_ramp_min: timedelta
    morning_ramp_max: timedelta
    evening_ramp_min: timedelta
    evening_ramp_max: timedelta


@dataclass(frozen=True, slots=True)
class DaylightWindow:
    effective_dawn: datetime
    effective_sunrise: datetime
    effective_sunset: datetime
    effective_dusk: datetime


def _clamp(td: timedelta, lo: timedelta, hi: timedelta) -> timedelta:
    if td < lo:
        return lo
    if td > hi:
        return hi
    return td


def synthesize_daylight_window(
    raw_sunrise: datetime | None,
    raw_sunset: datetime | None,
    raw_dawn: datetime | None,
    raw_dusk: datetime | None,
    solar_noon: datetime,
    noon_elevation_deg: float,
    limits: DaylightLimitsConfig,
) -> DaylightWindow:
    if raw_sunrise is not None and raw_sunset is not None and raw_sunrise > raw_sunset:
        raise ValueError(
            f"raw_sunrise ({raw_sunrise}) is after raw_sunset ({raw_sunset})"
        )

    both_present = raw_sunrise is not None and raw_sunset is not None
    neither_present = raw_sunrise is None and raw_sunset is None

    if both_present:
        assert raw_sunrise is not None and raw_sunset is not None
        raw_duration = raw_sunset - raw_sunrise
        daylight = _clamp(raw_duration, limits.daylight_min, limits.daylight_max)
    elif neither_present:
        if noon_elevation_deg > 0:
            daylight = _clamp(timedelta(hours=24), limits.daylight_min, limits.daylight_max)
        else:
            daylight = _clamp(timedelta(0), limits.daylight_min, limits.daylight_max)
    else:
        daylight = _clamp(timedelta(hours=24), limits.daylight_min, limits.daylight_max)

    half = daylight / 2
    effective_sunrise = solar_noon - half
    effective_sunset = solar_noon + half

    if raw_dawn is not None and raw_sunrise is not None:
        morning_ramp = _clamp(
            raw_sunrise - raw_dawn,
            limits.morning_ramp_min,
            limits.morning_ramp_max,
        )
    else:
        morning_ramp = limits.morning_ramp_max

    if raw_dusk is not None and raw_sunset is not None:
        evening_ramp = _clamp(
            raw_dusk - raw_sunset,
            limits.evening_ramp_min,
            limits.evening_ramp_max,
        )
    else:
        evening_ramp = limits.evening_ramp_max

    effective_dawn = effective_sunrise - morning_ramp
    effective_dusk = effective_sunset + evening_ramp

    return DaylightWindow(
        effective_dawn=effective_dawn,
        effective_sunrise=effective_sunrise,
        effective_sunset=effective_sunset,
        effective_dusk=effective_dusk,
    )
