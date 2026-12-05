from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from .const import COLOR_ATTRS, COLOR_ATTRS_LEGACY

BRIGHTNESS_TOLERANCE = 5
COLOR_TEMP_TOLERANCE_KELVIN = 50
RGB_CHANNEL_TOLERANCE = 8
HS_TOLERANCE = 5.0
XY_TOLERANCE = 0.02

_NON_CT_COLOR_ATTRS: frozenset[str] = frozenset(
    {a for a in (COLOR_ATTRS | COLOR_ATTRS_LEGACY) if a not in ("color_temp", "color_temp_kelvin")}
)

_TRACKED_COLOR_ATTRS: frozenset[str] = frozenset(
    {"color_temp_kelvin", "rgb_color", "rgbw_color", "rgbww_color", "hs_color", "xy_color"}
)


@dataclass(frozen=True)
class ExternalTurnOnDecision:
    brightness_manual: bool
    color_manual: bool


def classify_external_turn_on(
    reported_attrs: Mapping[str, object],
    last_applied: Mapping[str, object] | None,
) -> ExternalTurnOnDecision:
    if last_applied is None:
        return ExternalTurnOnDecision(brightness_manual=False, color_manual=False)

    brightness_manual = _classify_brightness(reported_attrs, last_applied)
    color_manual = _classify_color(reported_attrs, last_applied)
    return ExternalTurnOnDecision(brightness_manual=brightness_manual, color_manual=color_manual)


def _classify_brightness(reported: Mapping[str, object], cached: Mapping[str, object]) -> bool:
    reported_b = cast("int | float | None", reported.get("brightness"))
    if reported_b is None:
        return False
    cached_b = cast("int | float | None", cached.get("brightness"))
    if cached_b is None:
        return True
    return abs(reported_b - cached_b) > BRIGHTNESS_TOLERANCE


def _classify_color(reported: Mapping[str, object], cached: Mapping[str, object]) -> bool:
    cached_color = {k: v for k, v in cached.items() if k in _TRACKED_COLOR_ATTRS and v is not None}
    cached_has_non_ct = any(k != "color_temp_kelvin" for k in cached_color)

    if cached_has_non_ct:
        for key, cached_val in cached_color.items():
            reported_val = reported.get(key)
            if reported_val is None:
                continue
            if not _color_value_matches(key, reported_val, cached_val):
                return True
        return False

    reported_mode = reported.get("color_mode")
    if reported_mode not in (None, "color_temp", "onoff", "brightness", "unknown"):
        return any(reported.get(a) is not None for a in _NON_CT_COLOR_ATTRS)

    if "color_temp_kelvin" not in cached_color:
        return False
    reported_ct = reported.get("color_temp_kelvin")
    if reported_ct is None:
        return False
    return not _color_value_matches("color_temp_kelvin", reported_ct, cached_color["color_temp_kelvin"])


def _color_value_matches(key: str, reported: object, cached: object) -> bool:
    if key == "color_temp_kelvin":
        return abs(int(cast("str | float", reported)) - int(cast("str | float", cached))) <= COLOR_TEMP_TOLERANCE_KELVIN
    if key in ("rgb_color", "rgbw_color", "rgbww_color"):
        return _channels_within(reported, cached, RGB_CHANNEL_TOLERANCE)
    if key == "hs_color":
        return _channels_within(reported, cached, HS_TOLERANCE)
    if key == "xy_color":
        return _channels_within(reported, cached, XY_TOLERANCE)
    return reported == cached


def _channels_within(a: object, b: object, tolerance: float) -> bool:
    if not isinstance(a, Sequence) or not isinstance(b, Sequence):
        return False
    if len(a) != len(b):
        return False
    return all(abs(float(x) - float(y)) <= tolerance for x, y in zip(a, b, strict=True))
