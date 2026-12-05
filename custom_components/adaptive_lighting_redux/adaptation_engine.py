"""
AdaptationEngine: decides WHAT adaptive values to apply to a specific light.

Pure Python core — takes LightCapabilities + ManualState + AdaptiveValues
and produces a ServiceData dict (or None if nothing to adapt).

No HA imports. The controller calls this and passes results to LightAdapter.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .capability_checker import CM_COLOR_TEMP, CM_RGBWW, LightCapabilities
from .const import AdaptMode
from .manual_control import ManualControlTracker
from .sun_tracker import AdaptiveValues

KelvinToRgb = Callable[[int], tuple[int, int, int]]


@dataclass
class AdaptationDecision:
    """
    Output of the engine for a single light at a moment in time.

    Contains the service_data dict to pass to light.turn_on,
    or is empty if nothing should be adapted.
    """

    entity_id: str
    service_data: dict[str, Any]

    @property
    def has_changes(self) -> bool:
        return bool(self.service_data)

    def with_transition(self, transition_seconds: int) -> AdaptationDecision:
        """Return a copy with transition added to service_data."""
        if not self.service_data:
            return self
        return AdaptationDecision(
            entity_id=self.entity_id,
            service_data={**self.service_data, "transition": transition_seconds},
        )


class AdaptationEngine:
    """
    Computes what light.turn_on parameters to use for a given light.

    Decision flow:
    1. Check if brightness should be adapted (capability + adapt_mode + manual state).
    2. Check if color_temp should be adapted (capability + adapt_mode + manual state).
    3. Build service_data with only the attributes that should change.
    4. Return AdaptationDecision (may have empty service_data if nothing to adapt).
    """

    def compute(
        self,
        *,
        entity_id: str,
        adaptive_values: AdaptiveValues,
        capabilities: LightCapabilities,
        manual_tracker: ManualControlTracker,
        adapt_mode: AdaptMode,
        kelvin_to_rgb: KelvinToRgb,
        sleep_mode: bool = False,
        sleep_brightness_pct: int = 1,
        sleep_color_temp: int = 1000,
        kelvin_clamp: tuple[int, int] | None = None,
    ) -> AdaptationDecision:
        """
        Compute the service_data dict for a single light.

        ``kelvin_to_rgb`` converts a Kelvin value to an sRGB triple. Production
        passes ``homeassistant.util.color.color_temperature_to_rgb``; tests pass
        a stub. Keeps this module HA-free.

        ``kelvin_clamp`` is an optional ``(min_k, max_k)`` applied AFTER the
        ideal Kelvin is computed and BEFORE color attrs are derived. Used by
        room color normalization to keep sibling lights at a shared Kelvin.
        """
        service_data: dict[str, Any] = {}

        if sleep_mode:
            brightness_pct = sleep_brightness_pct
            color_temp_k = sleep_color_temp
        else:
            brightness_pct = adaptive_values.brightness_pct
            color_temp_k = adaptive_values.color_temp_kelvin

        if kelvin_clamp is not None:
            color_temp_k = _clamp(color_temp_k, kelvin_clamp)

        if capabilities.supports_brightness and manual_tracker.should_adapt_brightness(entity_id, adapt_mode):
            service_data["brightness"] = _pct_to_brightness(brightness_pct)

        if capabilities.supports_color_temp and manual_tracker.should_adapt_color(entity_id, adapt_mode):
            service_data.update(color_attrs_for_kelvin(capabilities, color_temp_k, kelvin_to_rgb))

        return AdaptationDecision(entity_id=entity_id, service_data=service_data)

    def compute_for_sleep_toggle(
        self,
        *,
        entity_id: str,
        sleep_mode: bool,
        capabilities: LightCapabilities,
        adaptive_values: AdaptiveValues,
        sleep_brightness_pct: int,
        sleep_color_temp: int,
        kelvin_to_rgb: KelvinToRgb,
        kelvin_clamp: tuple[int, int] | None = None,
    ) -> AdaptationDecision:
        """
        Compute values for when sleep mode is toggled on/off.

        Sleep toggle always adapts everything regardless of manual state.
        ``kelvin_clamp`` is applied after the ideal kelvin is selected.
        """
        service_data: dict[str, Any] = {}

        if sleep_mode:
            bpct = sleep_brightness_pct
            ctk = sleep_color_temp
        else:
            bpct = adaptive_values.brightness_pct
            ctk = adaptive_values.color_temp_kelvin

        if kelvin_clamp is not None:
            ctk = _clamp(ctk, kelvin_clamp)

        if capabilities.supports_brightness:
            service_data["brightness"] = _pct_to_brightness(bpct)
        if capabilities.supports_color_temp:
            service_data.update(color_attrs_for_kelvin(capabilities, ctk, kelvin_to_rgb))

        return AdaptationDecision(entity_id=entity_id, service_data=service_data)


def color_attrs_for_kelvin(
    capabilities: LightCapabilities,
    kelvin: int,
    kelvin_to_rgb: KelvinToRgb,
) -> dict[str, Any]:
    """
    Pick the right service-data key(s) to express ``kelvin`` for this light.

    Clamp native ``color_temp`` requests to the reported range when available.
    RGBWW lights also take ``color_temp_kelvin`` for HA to convert.
    RGB/RGBW/HS/XY-only lights instead
    receive a pre-synthesized ``rgb_color`` because HA's emulated
    CT→HS→RGB→RGBW path collapses to white at daylight kelvins.
    """
    if CM_COLOR_TEMP in capabilities.supported_color_modes:
        min_kelvin = capabilities.min_color_temp_kelvin
        max_kelvin = capabilities.max_color_temp_kelvin
        if min_kelvin is not None and max_kelvin is not None:
            kelvin = _clamp(kelvin, (min_kelvin, max_kelvin))
        return {"color_temp_kelvin": kelvin}
    if CM_RGBWW in capabilities.supported_color_modes:
        return {"color_temp_kelvin": kelvin}
    return {"rgb_color": kelvin_to_rgb(kelvin)}


def _pct_to_brightness(pct: int) -> int:
    """Convert brightness percent (1-100) to HA brightness (1-255)."""
    return max(1, min(255, round(pct * 255 / 100)))


def _clamp(kelvin: int, bounds: tuple[int, int]) -> int:
    lo, hi = bounds
    if lo > hi:
        lo, hi = hi, lo
    return max(lo, min(hi, kelvin))


def _brightness_to_pct(brightness: int) -> int:
    """Convert HA brightness (0-255) to percent (0-100)."""
    return round(brightness * 100 / 255)
