"""
SunTracker: pure Python circadian curve computation.

Zero Home Assistant imports — fully unit-testable without mocking.
The coordinator fetches SolarEvents from HA and passes them in.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal


# ── Data classes ──────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SolarEvents:
    """Solar event timestamps for a single day (UTC datetimes)."""

    dawn: datetime
    sunrise: datetime
    noon: datetime
    sunset: datetime
    dusk: datetime

    def __post_init__(self) -> None:
        """Validate ordering."""
        if not (self.dawn <= self.sunrise <= self.noon <= self.sunset <= self.dusk):
            raise ValueError(
                f"Solar events must be ordered: dawn≤sunrise≤noon≤sunset≤dusk, "
                f"got {self.dawn} {self.sunrise} {self.noon} {self.sunset} {self.dusk}"
            )


@dataclass(frozen=True)
class SunConfig:
    """Configuration for the sun tracker."""

    min_color_temp: int  # Kelvin, warmest (e.g. 2700)
    max_color_temp: int  # Kelvin, coolest (e.g. 6500)
    min_brightness: int  # percent 1-100
    max_brightness: int  # percent 1-100
    sleep_color_temp: int  # Kelvin (e.g. 1000)
    sleep_brightness: int  # percent 1-100
    sunrise_offset_minutes: int  # offset applied to sunrise/sunset timestamps
    sunset_offset_minutes: int
    brightness_mode: Literal["default", "linear", "tanh"] = "default"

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


# ── Core computation ──────────────────────────────────────────────────────────


class SunTracker:
    """
    Computes adaptive brightness and color temperature from solar events.

    Algorithm (from original Adaptive Lighting, cleaned up):
      1. Compute normalized sun_position ∈ [-1, 1] via piecewise parabola.
         Positive = daytime (sunrise→sunset), negative = nighttime.
      2. Map sun_position → brightness via selected mode.
      3. Map sun_position → color_temp_kelvin linearly.
    """

    def __init__(self, config: SunConfig) -> None:
        self._config = config

    def compute(self, now: datetime, events: SolarEvents) -> AdaptiveValues:
        """
        Compute adaptive values for the given moment.

        Args:
            now: Current UTC datetime.
            events: Solar events for today (UTC).

        Returns:
            AdaptiveValues with brightness_pct, color_temp_kelvin, sun_position.
        """
        cfg = self._config
        sun_pos = self._sun_position(now, events)
        brightness = self._compute_brightness(sun_pos, cfg)
        color_temp = self._compute_color_temp(sun_pos, cfg)
        return AdaptiveValues(
            brightness_pct=brightness,
            color_temp_kelvin=color_temp,
            sun_position=round(sun_pos, 4),
        )

    # ── Internal helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _sun_position(now: datetime, events: SolarEvents) -> float:
        """
        Compute normalized sun position in [-1, 1].

        Uses a piecewise parabola anchored at solar events:
          - Between sunrise and noon: parabola from 0 → 1 → ...
          - Between noon and sunset: parabola from ... → 1 → 0
          - Between sunset and midnight/next sunrise: negative parabola
          - Between midnight and sunrise: negative parabola

        Formula: p = k * (1 - ((t - h) / (h - x))^2)
          where h = midpoint of interval, k = +1 (day) or -1 (night),
          x = start of interval, t = now (as timestamp).
        """
        # Convert to float timestamps for arithmetic
        t = _ts(now)
        dawn = _ts(events.dawn)
        sunrise = _ts(events.sunrise)
        noon = _ts(events.noon)
        sunset = _ts(events.sunset)
        dusk = _ts(events.dusk)

        # --- Daytime: sunrise → sunset ---
        if sunrise <= t <= sunset:
            # Two sub-parabolas: sunrise→noon (rising) and noon→sunset (falling)
            if t <= noon:
                # Rising: 0 at sunrise, peaks at 1 at noon
                return _parabola(t, x=sunrise, h=noon, k=1.0)
            else:
                # Falling: peaks at 1 at noon, 0 at sunset
                return _parabola(t, x=sunset, h=noon, k=1.0)

        # --- Nighttime: sunset → next sunrise (use symmetric around midnight) ---
        # Treat midnight as midpoint between sunset and dawn
        # For simplicity: map t to [-1, 0] between sunset and sunrise
        # The nadir (-1) is at the midpoint of (sunset, dawn)
        mid_night = (
            (dusk + (dawn - dusk + 86400) % 86400)
            if dusk > dawn
            else (dusk + dawn) / 2
        )

        # Re-derive midnight as midpoint between dusk and dawn (possibly next day)
        # Use a simpler approach: linear negative arc from 0 at sunset to -1 at midnight to 0 at sunrise
        if t > sunset:
            # Between sunset and end of day (or dusk)
            # Normalize: 0 at sunset, -1 at midpoint toward dawn
            duration = (dawn + 86400 - sunset) if dawn < sunset else (dawn - sunset)
            mid = sunset + duration / 2
            return _parabola(t, x=sunset, h=mid, k=-1.0)
        else:
            # Before sunrise (early morning)
            duration = (dawn - (sunset - 86400)) if sunset > dawn else (dawn - sunset)
            mid = dawn - duration / 2
            return _parabola(t, x=dawn, h=mid, k=-1.0)

    @staticmethod
    def _compute_brightness(sun_pos: float, cfg: SunConfig) -> int:
        """Map sun_position → brightness percent."""
        bmin = cfg.min_brightness
        bmax = cfg.max_brightness

        if cfg.brightness_mode == "default":
            if sun_pos >= 0:
                raw = bmax
            else:
                # Linear: bmin at sun_pos=-1, bmax at sun_pos=0
                raw = bmin + (bmax - bmin) * (1.0 + sun_pos)

        elif cfg.brightness_mode == "linear":
            # Full linear: bmin at sun_pos=-1, bmax at sun_pos=+1
            raw = bmin + (bmax - bmin) * (sun_pos + 1.0) / 2.0

        elif cfg.brightness_mode == "tanh":
            # Smooth S-curve via tanh
            raw = bmin + (bmax - bmin) * (math.tanh(2.0 * sun_pos) + 1.0) / 2.0

        else:
            raw = bmax

        return max(bmin, min(bmax, round(raw)))

    @staticmethod
    def _compute_color_temp(sun_pos: float, cfg: SunConfig) -> int:
        """Map sun_position → color_temp_kelvin."""
        tmin = cfg.min_color_temp  # warmest (low K)
        tmax = cfg.max_color_temp  # coolest (high K)

        if sun_pos >= 0:
            # Daytime: warm at sunrise/sunset (pos≈0), cool at noon (pos=1)
            raw = tmin + (tmax - tmin) * sun_pos
        else:
            # Nighttime: stays at warmest (or sleep temp, handled by caller)
            raw = tmin

        # Round to nearest 50K for clean values
        rounded = round(raw / 50) * 50
        return max(tmin, min(tmax, rounded))


# ── Utilities ─────────────────────────────────────────────────────────────────


def _ts(dt: datetime) -> float:
    """Convert datetime to Unix timestamp float."""
    return dt.timestamp()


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
