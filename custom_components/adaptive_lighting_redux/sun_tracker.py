"""
SunTracker: pure Python circadian curve computation.

Zero Home Assistant imports — fully unit-testable without mocking.
The controller fetches SolarEvents from HA and passes them in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from .daylight_control import BrightnessRampOverrides, DaylightWindow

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
    brightness_mode: Literal["circadian"] = "circadian"
    color_mode: Literal["circadian"] = "circadian"

    def __post_init__(self) -> None:
        if self.min_color_temp >= self.max_color_temp:
            raise ValueError("min_color_temp must be < max_color_temp")
        if not (1 <= self.min_brightness <= self.max_brightness <= 100):
            raise ValueError("brightness must satisfy 1 ≤ min ≤ max ≤ 100")


@dataclass(frozen=True)
class _CurveSample:
    config: CurveConfig
    brightness_progress: float
    color_progress: float


@dataclass(frozen=True)
class AdaptiveValues:
    """Output of the sun tracker for a given moment."""

    brightness_pct: int  # 1-100
    color_temp_kelvin: int  # e.g. 2700-6500
    sun_position: float  # -1.0 to 1.0 (informational)
    _curve: _CurveSample | None = field(default=None, repr=False, compare=False)

    def with_overrides(
        self,
        *,
        min_brightness: int | None = None,
        max_brightness: int | None = None,
        min_color_temp: int | None = None,
        max_color_temp: int | None = None,
    ) -> AdaptiveValues:
        """Evaluate the same curve sample with this light's configured endpoints."""
        curve = self._curve
        if curve is None or (min_brightness, max_brightness, min_color_temp, max_color_temp) == (
            None,
            None,
            None,
            None,
        ):
            return self
        cfg = curve.config
        return AdaptiveValues(
            brightness_pct=_interpolate(
                curve.brightness_progress, cfg.min_brightness, cfg.max_brightness, min_brightness, max_brightness
            ),
            color_temp_kelvin=_interpolate(
                curve.color_progress, cfg.min_color_temp, cfg.max_color_temp, min_color_temp, max_color_temp
            ),
            sun_position=self.sun_position,
        )


def _interpolate(
    progress: float, minimum: int, maximum: int, min_override: int | None = None, max_override: int | None = None
) -> int:
    low = minimum if min_override is None else min_override
    high = maximum if max_override is None else max_override
    if low > high:
        # A lone override wins over the inherited endpoint; two conflicting overrides keep the ceiling.
        return low if max_override is None else high
    return round(low + (high - low) * progress)


# ── Core computation ──────────────────────────────────────────────────────────


class SunTracker:
    """
    Computes adaptive brightness and color temperature.

    Algorithm:
      1. Compute normalized sun_position in [-1, 1] from configured anchor events
         via piecewise parabola. Positive = daytime, negative = nighttime.
      2. Compute brightness progress using the configured ramps and schedule.
      3. Compute color temperature progress using the daylight ramps.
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
    ) -> AdaptiveValues | None:
        """Compute adaptive values from sun position (anchor-based) and true sun elevation."""
        if sun_pos is None and events is None and daylight_window is None:
            return None

        cfg = self._config
        brightness_progress = (
            _smoothstep(
                _ramp_progress(
                    now, events, _ramp_times(events, daylight_window, brightness_overrides), missing_geometry=1.0
                )
            )
            if cfg.brightness_mode == "circadian"
            else 1.0
        )
        color_progress = _ramp_progress(now, events, _ramp_times(events, daylight_window), missing_geometry=0.0)
        stored_sun_pos = 0.0 if sun_pos is None else round(sun_pos, 4)
        return AdaptiveValues(
            brightness_pct=_interpolate(brightness_progress, cfg.min_brightness, cfg.max_brightness),
            color_temp_kelvin=_interpolate(color_progress, cfg.min_color_temp, cfg.max_color_temp),
            sun_position=stored_sun_pos,
            _curve=_CurveSample(cfg, brightness_progress, color_progress),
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


def _ramp_progress(
    now: datetime,
    events: SolarEvents | None,
    ramps: tuple[datetime | None, datetime | None, datetime | None, datetime | None],
    *,
    missing_geometry: float,
) -> float:
    morning_start, morning_end, evening_start, evening_end = ramps

    if morning_start is None or morning_end is None or evening_start is None or evening_end is None:
        if events is not None and events.sunrise is not None and events.sunset is not None:
            return 1.0 if events.sunrise <= now <= events.sunset else 0.0
        return missing_geometry

    if now < morning_start:
        return 0.0
    if now <= morning_end:
        span = (morning_end - morning_start).total_seconds()
        return (now - morning_start).total_seconds() / span if span > 0 else 1.0
    if now < evening_start:
        return 1.0
    if now <= evening_end:
        span = (evening_end - evening_start).total_seconds()
        return (evening_end - now).total_seconds() / span if span > 0 else 0.0
    return 0.0
