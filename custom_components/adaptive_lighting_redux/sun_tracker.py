"""
SunTracker: pure Python circadian curve computation.

Zero Home Assistant imports — fully unit-testable without mocking.
The controller fetches SolarEvents from HA and passes them in.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from .daylight_control import BrightnessRampOverrides, DaylightWindow

_CT_ELEVATION_MIN_DEG = -6.0
_CT_ELEVATION_MAX_DEG = 30.0

# ── Data classes ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class SolarEvents:
    """Solar event timestamps for a single day (UTC datetimes)."""

    dawn: datetime
    noon: datetime
    dusk: datetime
    sunrise: datetime | None = field(default=None)
    sunset: datetime | None = field(default=None)
    raw_sunrise: datetime | None = None
    raw_sunset: datetime | None = None
    visible_sunrise: datetime | None = None
    visible_sunset: datetime | None = None
    morning_ramp_start: datetime | None = None
    morning_ramp_end: datetime | None = None
    evening_ramp_start: datetime | None = None
    evening_ramp_end: datetime | None = None

    def __post_init__(self) -> None:
        """Validate ordering: dawn≤noon≤dusk always; sunrise/sunset inserted when present."""
        if not (self.dawn <= self.noon <= self.dusk):
            raise ValueError(
                f"Solar events must be ordered: dawn≤noon≤dusk, got dawn={self.dawn} noon={self.noon} dusk={self.dusk}"
            )
        if self.sunrise is not None and not (self.dawn <= self.sunrise <= self.noon):
            raise ValueError(
                f"Solar events must be ordered: dawn≤sunrise≤noon, "
                f"got dawn={self.dawn} sunrise={self.sunrise} noon={self.noon}"
            )
        if self.sunset is not None and not (self.noon <= self.sunset <= self.dusk):
            raise ValueError(
                f"Solar events must be ordered: noon≤sunset≤dusk, "
                f"got noon={self.noon} sunset={self.sunset} dusk={self.dusk}"
            )


@dataclass(frozen=True)
class CurveConfig:
    """Configuration for the sun tracker."""

    min_color_temp: int  # Kelvin, warmest (e.g. 2700)
    max_color_temp: int  # Kelvin, coolest (e.g. 6500)
    min_brightness: int  # percent 1-100
    max_brightness: int  # percent 1-100
    sleep_color_temp: int  # Kelvin (e.g. 1000)
    sleep_brightness: int  # percent 1-100
    brightness_mode: Literal["natural", "linear", "tanh", "circadian"] = "natural"
    color_mode: Literal["elevation", "circadian"] = "circadian"

    def __post_init__(self) -> None:
        if self.min_color_temp >= self.max_color_temp:
            raise ValueError("min_color_temp must be < max_color_temp")
        if not (1 <= self.min_brightness <= self.max_brightness <= 100):
            raise ValueError("brightness must satisfy 1 ≤ min ≤ max ≤ 100")


@dataclass(frozen=True)
class AdaptiveValues:
    """Output of the sun tracker for a given moment."""

    brightness_pct: int  # 1-100
    color_temp_kelvin: int  # e.g. 2700-6500
    sun_position: float  # -1.0 to 1.0 (informational)


@dataclass(frozen=True)
class LightClamp:
    """Per-light min/max overrides applied after shared curve computation."""

    min_brightness: int | None = None
    max_brightness: int | None = None
    min_color_temp: int | None = None
    max_color_temp: int | None = None


def clamp_adaptive_values(values: AdaptiveValues, clamp: LightClamp) -> AdaptiveValues:
    brightness = values.brightness_pct
    color_temp = values.color_temp_kelvin

    if clamp.min_brightness is not None:
        brightness = max(brightness, clamp.min_brightness)
    if clamp.max_brightness is not None:
        brightness = min(brightness, clamp.max_brightness)
    if clamp.min_color_temp is not None:
        color_temp = max(color_temp, clamp.min_color_temp)
    if clamp.max_color_temp is not None:
        color_temp = min(color_temp, clamp.max_color_temp)

    if brightness == values.brightness_pct and color_temp == values.color_temp_kelvin:
        return values
    return AdaptiveValues(
        brightness_pct=brightness,
        color_temp_kelvin=color_temp,
        sun_position=values.sun_position,
    )


# ── Core computation ──────────────────────────────────────────────────────────


class SunTracker:
    """
    Computes adaptive brightness and color temperature.

    Algorithm:
      1. Compute normalized sun_position in [-1, 1] from configured anchor events
         via piecewise parabola. Positive = daytime, negative = nighttime.
      2. Map sun_position -> brightness via selected mode (anchor-driven).
      3. Map TRUE sun elevation (degrees) -> color_temp_kelvin via linear ramp,
         independent of configured anchors so CT always tracks the real sun.
    """

    def __init__(self, config: CurveConfig) -> None:
        self._config = config

    def compute_from_position(
        self,
        sun_pos: float | None,
        sun_elevation_deg: float,
        *,
        now: datetime,
        events: SolarEvents | None,
        daylight_window: DaylightWindow | None = None,
        brightness_overrides: BrightnessRampOverrides | None = None,
    ) -> AdaptiveValues:
        """Compute adaptive values from sun position (anchor-based) and true sun elevation."""
        cfg = self._config
        brightness = self._compute_brightness(
            sun_pos, cfg, now, events, sun_elevation_deg, daylight_window, brightness_overrides
        )
        if cfg.color_mode == "circadian" and (events is not None or daylight_window is not None):
            color_temp = _circadian_color_temp(now, events, cfg, daylight_window)
        else:
            color_temp = self._compute_color_temp_from_elevation(sun_elevation_deg, cfg)
        stored_sun_pos = 0.0 if sun_pos is None else round(sun_pos, 4)
        return AdaptiveValues(
            brightness_pct=brightness,
            color_temp_kelvin=color_temp,
            sun_position=stored_sun_pos,
        )

    # ── Internal helpers ──────────────────────────────────────────────────────

    @staticmethod
    def sun_position(
        now: datetime,
        events: SolarEvents | None,
        daylight_window: DaylightWindow | None = None,
    ) -> float | None:
        if daylight_window is not None:
            eff_sunrise = daylight_window.effective_sunrise
            eff_sunset = daylight_window.effective_sunset
            noon = events.noon if events is not None else eff_sunrise + (eff_sunset - eff_sunrise) / 2
            return _sun_position_from_anchors(now, eff_sunrise, noon, eff_sunset)

        if events is not None and events.sunrise is not None and events.sunset is not None:
            return _sun_position_from_anchors(now, events.sunrise, events.noon, events.sunset)

        return None

    @staticmethod
    def _compute_brightness(
        sun_pos: float | None,
        cfg: CurveConfig,
        now: datetime,
        events: SolarEvents | None,
        current_elevation_deg: float,
        daylight_window: DaylightWindow | None = None,
        brightness_overrides: BrightnessRampOverrides | None = None,
    ) -> int:
        bmin = cfg.min_brightness
        bmax = cfg.max_brightness

        if sun_pos is None:
            return bmax if current_elevation_deg >= 0.0 else bmin

        if cfg.brightness_mode == "natural":
            raw = bmax if sun_pos >= 0 else bmin + (bmax - bmin) * (1.0 + sun_pos)

        elif cfg.brightness_mode == "linear":
            raw = bmin + (bmax - bmin) * (sun_pos + 1.0) / 2.0

        elif cfg.brightness_mode == "tanh":
            raw = bmin + (bmax - bmin) * (math.tanh(2.0 * sun_pos) + 1.0) / 2.0

        elif cfg.brightness_mode == "circadian":
            if events is None and daylight_window is None:
                raw = float(bmax) if current_elevation_deg >= 0.0 else float(bmin)
            else:
                raw = _circadian_brightness(now, events, bmin, bmax, daylight_window, brightness_overrides)

        else:
            raw = bmax

        return max(bmin, min(bmax, round(raw)))

    @staticmethod
    def _compute_color_temp_from_elevation(sun_elevation_deg: float, cfg: CurveConfig) -> int:
        """Map true sun elevation -> color_temp_kelvin via linear ramp -6 deg .. +30 deg, snapped to 50 K."""
        tmin = cfg.min_color_temp
        tmax = cfg.max_color_temp
        if sun_elevation_deg <= _CT_ELEVATION_MIN_DEG:
            return tmin
        if sun_elevation_deg >= _CT_ELEVATION_MAX_DEG:
            return tmax
        t = (sun_elevation_deg - _CT_ELEVATION_MIN_DEG) / (_CT_ELEVATION_MAX_DEG - _CT_ELEVATION_MIN_DEG)
        raw = tmin + (tmax - tmin) * t
        rounded = round(raw / 50) * 50
        return max(tmin, min(tmax, rounded))


# ── Utilities ─────────────────────────────────────────────────────────────────


def _ts(dt: datetime) -> float:
    """Convert datetime to Unix timestamp float."""
    return dt.timestamp()


def _sun_position_from_anchors(now: datetime, sunrise: datetime, noon: datetime, sunset: datetime) -> float:
    """Piecewise parabola: +1 at noon, 0 at sunrise/sunset, negative at night."""
    t = _ts(now)
    sr = _ts(sunrise)
    no = _ts(noon)
    ss = _ts(sunset)

    if sr <= t <= ss:
        if t <= no:
            return _parabola(t, x=sr, h=no, k=1.0)
        return _parabola(t, x=ss, h=no, k=1.0)

    if t > ss:
        next_sunrise = sr + 86400
        mid = (ss + next_sunrise) / 2
        return _parabola(t, x=ss, h=mid, k=-1.0)
    prev_sunset = ss - 86400
    mid = (prev_sunset + sr) / 2
    return _parabola(t, x=sr, h=mid, k=-1.0)


def _parabola(t: float, x: float, h: float, k: float) -> float:
    """
    Evaluate parabola: f(t) = k * (1 - ((t - h) / (h - x))^2).

    Vertex is at (h, k), zeros at x and 2*h - x.
    Clamped to [-1, 1].
    """
    if h == x:
        return k
    val = k * (1.0 - ((t - h) / (h - x)) ** 2)
    return max(-1.0, min(1.0, val))


def _smoothstep(t: float) -> float:
    """Smoothstep s(t) = 3t**2 - 2t**3 on clamped t in [0, 1]."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


def _ramp_times(
    events: SolarEvents | None,
    daylight_window: DaylightWindow | None,
    brightness_overrides: BrightnessRampOverrides | None = None,
) -> tuple[datetime | None, datetime | None, datetime | None, datetime | None]:
    if daylight_window is not None:
        morning_start: datetime | None = daylight_window.effective_dawn
        morning_end: datetime | None = daylight_window.effective_sunrise
        evening_start: datetime | None = daylight_window.effective_sunset
        evening_end: datetime | None = daylight_window.effective_dusk
    elif events is not None:
        morning_start = events.morning_ramp_start
        morning_end = events.morning_ramp_end
        evening_start = events.evening_ramp_start
        evening_end = events.evening_ramp_end
    else:
        morning_start = None
        morning_end = None
        evening_start = None
        evening_end = None

    if brightness_overrides is not None:
        if brightness_overrides.morning_start is not None:
            morning_start = brightness_overrides.morning_start
            morning_end = brightness_overrides.morning_end
        if brightness_overrides.evening_start is not None:
            evening_start = brightness_overrides.evening_start
            evening_end = brightness_overrides.evening_end

    return (morning_start, morning_end, evening_start, evening_end)


def _circadian_brightness(
    now: datetime,
    events: SolarEvents | None,
    bmin: int,
    bmax: int,
    daylight_window: DaylightWindow | None = None,
    brightness_overrides: BrightnessRampOverrides | None = None,
) -> float:
    morning_start, morning_end, evening_start, evening_end = _ramp_times(events, daylight_window, brightness_overrides)

    if morning_start is None or morning_end is None or evening_start is None or evening_end is None:
        if events is not None and events.sunrise is not None and events.sunset is not None:
            return float(bmax) if events.sunrise <= now <= events.sunset else float(bmin)
        return float(bmax)

    if now < morning_start:
        return float(bmin)
    if now <= morning_end:
        span = (morning_end - morning_start).total_seconds()
        if span <= 0.0:
            return float(bmax)
        t = (now - morning_start).total_seconds() / span
        return float(bmin) + (bmax - bmin) * _smoothstep(t)
    if now < evening_start:
        return float(bmax)
    if now <= evening_end:
        span = (evening_end - evening_start).total_seconds()
        if span <= 0.0:
            return float(bmin)
        t = (now - evening_start).total_seconds() / span
        return float(bmax) - (bmax - bmin) * _smoothstep(t)
    return float(bmin)


def _circadian_color_temp(
    now: datetime,
    events: SolarEvents | None,
    cfg: CurveConfig,
    daylight_window: DaylightWindow | None = None,
) -> int:
    morning_start, morning_end, evening_start, evening_end = _ramp_times(events, daylight_window)
    tmin = cfg.min_color_temp
    tmax = cfg.max_color_temp

    if morning_start is None or morning_end is None or evening_start is None or evening_end is None:
        if (
            events is not None
            and events.sunrise is not None
            and events.sunset is not None
            and events.sunrise <= now <= events.sunset
        ):
            return tmax
        return tmin

    if now < morning_start:
        return tmin
    if now <= morning_end:
        span = (morning_end - morning_start).total_seconds()
        if span <= 0:
            return tmax
        t = (now - morning_start).total_seconds() / span
        return round(tmin + (tmax - tmin) * t)
    if now < evening_start:
        return tmax
    if now <= evening_end:
        span = (evening_end - evening_start).total_seconds()
        if span <= 0:
            return tmin
        t = (now - evening_start).total_seconds() / span
        return round(tmax - (tmax - tmin) * t)
    return tmin
