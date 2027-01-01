"""Constants for Adaptive Lighting Redux."""

from __future__ import annotations

import logging
from datetime import time, timedelta
from enum import StrEnum
from functools import lru_cache
from typing import Final

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ATTR_BRIGHTNESS_STEP,
    ATTR_BRIGHTNESS_STEP_PCT,
    ATTR_COLOR_NAME,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
    ATTR_WHITE,
    ATTR_XY_COLOR,
)

from .sun_events import SunEventId

_LOGGER = logging.getLogger(__name__)

DOMAIN = "adaptive_lighting_redux"
VERSION = "0.1.0"

# ── Config entry keys ────────────────────────────────────────────────────────
CONF_ADAPT_MODE = "adapt_mode"  # AdaptMode enum, default ADAPT_PARTIAL
CONF_BRIGHTNESS_MODE = "brightness_mode"  # BrightnessMode enum (internal; not exposed in UI/YAML yet)
CONF_COLOR_MODE = "color_mode"  # ColorTemperatureMode enum (internal; not exposed in UI/YAML yet)
CONF_CONTROLLER_NAME = "name"
CONF_DAYLIGHT_MAX = "daylight_max"
CONF_DAYLIGHT_MIN = "daylight_min"
CONF_EVENING_RAMP_MAX = "evening_ramp_max"
CONF_EVENING_RAMP_MIN = "evening_ramp_min"
CONF_INTERVAL = "interval"  # int, seconds
CONF_LIGHT_ENTITY_ID = "light_entity_id"
CONF_LIGHTS = "lights"  # YAML-only; converted to ConfigSubentry objects at setup, never stored in options
CONF_MAX_BRIGHTNESS = "max_brightness"  # int, percent 1-100
CONF_MAX_COLOR_TEMP = "max_color_temp"  # int, Kelvin, coolest (e.g. 6500)
CONF_MIN_BRIGHTNESS = "min_brightness"  # int, percent 1-100
CONF_MIN_COLOR_TEMP = "min_color_temp"  # int, Kelvin, warmest (e.g. 2700)
CONF_MORNING_RAMP_MAX = "morning_ramp_max"
CONF_MORNING_RAMP_MIN = "morning_ramp_min"
CONF_OVERRIDE_ADAPT_MODE = "override_adapt_mode"
CONF_OVERRIDE_MAX_BRIGHTNESS = "override_max_brightness"
CONF_OVERRIDE_MAX_COLOR_TEMP = "override_max_color_temp"
CONF_AUTO_SLEEP_MODE = "auto_sleep_mode"  # bool; auto-enable sleep at evening_end, auto-disable at morning_start
CONF_OVERRIDE_MIN_BRIGHTNESS = "override_min_brightness"
CONF_OVERRIDE_MIN_COLOR_TEMP = "override_min_color_temp"
CONF_OVERRIDE_TURN_ON_TRANSITION = "override_turn_on_transition"
CONF_OVERRIDE_TURN_ON_TRANSITION_OVERRIDE = "override_turn_on_transition_override"
CONF_ROOM_COLOR_NORMALIZATION = "room_color_normalization"  # bool; clamp CT to room intersection
CONF_SLEEP_BRIGHTNESS = "sleep_brightness"  # int, percent 1-100
CONF_SLEEP_COLOR_TEMP = "sleep_color_temp"  # int, Kelvin
CONF_SLEEP_TIME = "sleep_time"
CONF_SLEEP_TRANSITION = "sleep_transition"  # int, seconds; used when sleep mode is toggled on/off
CONF_SUNRISE_EVENT = "sunrise_event"  # SunEventId, anchor for morning
CONF_SUNRISE_OFFSET_MINUTES = "sunrise_offset_minutes"  # int, ±180
CONF_SUNSET_EVENT = "sunset_event"  # SunEventId, anchor for evening
CONF_SUNSET_OFFSET_MINUTES = "sunset_offset_minutes"  # int, ±180
CONF_TRANSITION = "transition"  # int, seconds
CONF_TURN_ON_TRANSITION = "turn_on_transition"  # float, seconds; optional, only for turn-on adaptation
CONF_WAKE_TIME = "wake_time"
CONF_WORKAROUND = "workaround"  # WorkaroundType enum

# ── Defaults ─────────────────────────────────────────────────────────────────
DEFAULT_MIN_COLOR_TEMP = 2700
DEFAULT_MAX_COLOR_TEMP = 6500
DEFAULT_MIN_BRIGHTNESS = 15
DEFAULT_MAX_BRIGHTNESS = 100
DEFAULT_SLEEP_COLOR_TEMP = 1000
DEFAULT_SLEEP_BRIGHTNESS = 1
DEFAULT_TRANSITION = 45
DEFAULT_SLEEP_TRANSITION = 10
DEFAULT_AUTO_SLEEP_MODE = False
DEFAULT_INTERVAL = 90
# Extra seconds added to a light's running transition before the periodic tick
# is allowed to send another adaptive turn_on. Prevents the tick from racing a
# turn-on that is still ramping (HA fades brightness/color over the transition).
TRANSITION_SAFETY_MARGIN_S = 2
DEFAULT_ROOM_COLOR_NORMALIZATION = False
DEFAULT_SUNRISE_EVENT = SunEventId.SUNRISE
DEFAULT_SUNSET_EVENT = SunEventId.SUNSET
DEFAULT_OFFSET_MINUTES = 0
OFFSET_MIN_MINUTES = -180
OFFSET_MAX_MINUTES = 180
FALLBACK_SUNRISE_LOCAL = time(6, 0)
FALLBACK_SUNSET_LOCAL = time(18, 0)

# ── Enums ─────────────────────────────────────────────────────────────────────


class AdaptMode(StrEnum):
    """How AL handles lights that already have brightness/color set."""

    ADAPT_ALL = "adapt_all"  # Always adapt brightness and color
    ADAPT_PARTIAL = "adapt_partial"  # Adapt only attrs not manually set
    ADAPT_NONE = "adapt_none"  # Never adapt (useful for overrides)


DEFAULT_ADAPT_MODE = AdaptMode.ADAPT_PARTIAL
DEFAULT_DAYLIGHT_MIN = timedelta(hours=8)
DEFAULT_DAYLIGHT_MAX = timedelta(hours=16)
DEFAULT_MORNING_RAMP_MIN = timedelta(minutes=20)
DEFAULT_MORNING_RAMP_MAX = timedelta(hours=1, minutes=30)
DEFAULT_EVENING_RAMP_MIN = timedelta(hours=1)
DEFAULT_EVENING_RAMP_MAX = timedelta(hours=4)

_ADAPT_MODE_VALUES = frozenset(m.value for m in AdaptMode)


def coerce_adapt_mode(raw: object, default: AdaptMode = DEFAULT_ADAPT_MODE) -> AdaptMode:
    if isinstance(raw, AdaptMode):
        return raw
    if isinstance(raw, str):
        return _coerce_adapt_mode_str(raw, default)
    return _warn_and_default(raw, default)


@lru_cache(maxsize=32)
def _coerce_adapt_mode_str(raw: str, default: AdaptMode) -> AdaptMode:
    if raw in _ADAPT_MODE_VALUES:
        return AdaptMode(raw)
    return _warn_and_default(raw, default)


def _warn_and_default(raw: object, default: AdaptMode) -> AdaptMode:
    _LOGGER.warning("Unknown adapt_mode %r; falling back to %s", raw, default.value)
    return default


def coerce_override_adapt_mode(raw: object) -> AdaptMode | None:
    if raw is None or raw == "controller":
        return None
    return coerce_adapt_mode(raw)


class BrightnessMode(StrEnum):
    """Shape of the brightness curve."""

    CIRCADIAN = "circadian"  # Flat day with smoothstep twilight ramps


class ColorTemperatureMode(StrEnum):
    """Shape of the color temperature curve."""

    CIRCADIAN = "circadian"


DEFAULT_BRIGHTNESS_MODE = BrightnessMode.CIRCADIAN
DEFAULT_COLOR_MODE = ColorTemperatureMode.CIRCADIAN


class WorkaroundType(StrEnum):
    """Device-specific control modes."""

    AUTO = "auto"  # Detect automatically from device manufacturer/model and integration
    NONE = "none"
    TRADFRI = "tradfri"  # IKEA Tradfri canonical: split commands, no transitions
    TRADFRI_Z2M = "tradfri_z2m"  # IKEA Tradfri via Zigbee2MQTT 2.4.0+: split commands, with transitions
    KAJPLATS = "kajplats"


# ── Service names ─────────────────────────────────────────────────────────────
SERVICE_PREVIEW = "preview"
SERVICE_SET_MANUAL_CONTROL = "set_manual_control"
SERVICE_SET_INTENSITY = "set_intensity"
SERVICE_SET_SCHEDULE = "set_schedule"
SERVICE_TURN_ON = "turn_on"

# ── Misc ──────────────────────────────────────────────────────────────────────
SUBENTRY_TYPE_LIGHT = "light"
SUBENTRY_TYPE_CONTROLLER = "controller"
ENTRY_TYPE_SIMULATED = "simulated_lights"

# ── Light service-call attributes ────────────────────────────────────────────
BRIGHTNESS_ATTRS: frozenset[str] = frozenset(
    {ATTR_BRIGHTNESS, ATTR_BRIGHTNESS_PCT, ATTR_BRIGHTNESS_STEP, ATTR_BRIGHTNESS_STEP_PCT}
)
COLOR_ATTRS_LEGACY: frozenset[str] = frozenset({"color_temp", "hue_color", "kelvin"})
COLOR_ATTRS: frozenset[str] = (
    frozenset(
        {
            ATTR_COLOR_TEMP_KELVIN,
            ATTR_COLOR_NAME,
            ATTR_HS_COLOR,
            ATTR_RGB_COLOR,
            ATTR_RGBW_COLOR,
            ATTR_RGBWW_COLOR,
            ATTR_WHITE,
            ATTR_XY_COLOR,
        }
    )
    | COLOR_ATTRS_LEGACY
)

_UNSET: Final = object()
