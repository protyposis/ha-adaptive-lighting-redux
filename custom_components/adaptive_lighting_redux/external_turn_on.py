# pyright: reportMissingImports=false
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .const import COLOR_ATTRS, COLOR_ATTRS_LEGACY

BRIGHTNESS_TOLERANCE = 5
COLOR_TEMP_TOLERANCE_KELVIN = 50

_NON_CT_COLOR_ATTRS: frozenset[str] = frozenset(
    {a for a in (COLOR_ATTRS | COLOR_ATTRS_LEGACY) if a not in ("color_temp", "color_temp_kelvin")}
)


@dataclass(frozen=True)
class ExternalTurnOnDecision:
    brightness_manual: bool
    color_manual: bool


def classify_external_turn_on(
    reported_attrs: Mapping[str, Any],
    last_applied: Mapping[str, Any] | None,
) -> ExternalTurnOnDecision:
    if last_applied is None:
        return ExternalTurnOnDecision(brightness_manual=False, color_manual=False)

    reported_brightness = reported_attrs.get("brightness")
    cached_brightness = last_applied.get("brightness")

    if reported_brightness is None:
        brightness_manual = False
    elif cached_brightness is None or abs(reported_brightness - cached_brightness) > BRIGHTNESS_TOLERANCE:
        brightness_manual = True
    else:
        brightness_manual = False

    color_manual = False
    reported_mode = reported_attrs.get("color_mode")
    if reported_mode not in (None, "color_temp", "onoff", "brightness", "unknown"):
        color_manual = any(reported_attrs.get(a) is not None for a in _NON_CT_COLOR_ATTRS)

    if not color_manual:
        reported_ct = reported_attrs.get("color_temp_kelvin")
        cached_ct = last_applied.get("color_temp_kelvin")

        if reported_ct is None:
            color_manual = False
        elif cached_ct is None or abs(reported_ct - cached_ct) > COLOR_TEMP_TOLERANCE_KELVIN:
            color_manual = True
        else:
            color_manual = False

    return ExternalTurnOnDecision(brightness_manual=brightness_manual, color_manual=color_manual)
