"""
AdaptationEngine: decides WHAT adaptive values to apply to a specific light.

Pure Python core — takes LightCapabilities + ManualState + AdaptiveValues
and produces a ServiceData dict (or None if nothing to adapt).

No HA imports. The coordinator calls this and passes results to LightController.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .capability_checker import LightCapabilities
from .const import AdaptMode
from .manual_control import ManualControlTracker
from .sun_tracker import AdaptiveValues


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

    def with_transition(self, transition_seconds: int) -> "AdaptationDecision":
        """Return a copy with transition added to service_data."""
        if transition_seconds > 0 and self.service_data:
            return AdaptationDecision(
                entity_id=self.entity_id,
                service_data={**self.service_data, "transition": transition_seconds},
            )
        return self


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
        sleep_mode: bool = False,
        sleep_brightness_pct: int = 1,
        sleep_color_temp: int = 1000,
    ) -> AdaptationDecision:
        """
        Compute the service_data dict for a single light.

        Args:
            entity_id: Light entity ID.
            adaptive_values: Current computed brightness + color_temp from SunTracker.
            capabilities: Detected capabilities of the light.
            manual_tracker: Tracker holding manual override state.
            adapt_mode: How to handle manually-set attributes.
            sleep_mode: If True, use sleep brightness/color_temp instead of adaptive values.
            sleep_brightness_pct: Brightness to use in sleep mode.
            sleep_color_temp: Color temp (K) to use in sleep mode.

        Returns:
            AdaptationDecision with service_data (may be empty if nothing to adapt).
        """
        service_data: dict[str, Any] = {}

        # Determine effective values (sleep mode overrides sun tracker values)
        if sleep_mode:
            brightness_pct = sleep_brightness_pct
            color_temp_k = sleep_color_temp
        else:
            brightness_pct = adaptive_values.brightness_pct
            color_temp_k = adaptive_values.color_temp_kelvin

        # ── Brightness ────────────────────────────────────────────────────────
        if capabilities.supports_brightness:
            if manual_tracker.should_adapt_brightness(entity_id, adapt_mode):
                # Convert percent to HA brightness (0-255)
                service_data["brightness"] = _pct_to_brightness(brightness_pct)

        # ── Color temperature ─────────────────────────────────────────────────
        if capabilities.supports_color_temp:
            if manual_tracker.should_adapt_color(entity_id, adapt_mode):
                service_data["color_temp_kelvin"] = color_temp_k

        # ── Unsupported capabilities: skip silently ───────────────────────────
        # (color/HS not adapted by default — color_temp is preferred for circadian)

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
    ) -> AdaptationDecision:
        """
        Compute values for when sleep mode is toggled on/off.

        Sleep toggle always adapts everything regardless of manual state.
        """
        service_data: dict[str, Any] = {}

        if sleep_mode:
            bpct = sleep_brightness_pct
            ctk = sleep_color_temp
        else:
            bpct = adaptive_values.brightness_pct
            ctk = adaptive_values.color_temp_kelvin

        if capabilities.supports_brightness:
            service_data["brightness"] = _pct_to_brightness(bpct)
        if capabilities.supports_color_temp:
            service_data["color_temp_kelvin"] = ctk

        return AdaptationDecision(entity_id=entity_id, service_data=service_data)


# ── Utilities ─────────────────────────────────────────────────────────────────

def _pct_to_brightness(pct: int) -> int:
    """Convert brightness percent (1-100) to HA brightness (1-255)."""
    return max(1, min(255, round(pct * 255 / 100)))


def _brightness_to_pct(brightness: int) -> int:
    """Convert HA brightness (0-255) to percent (0-100)."""
    return round(brightness * 100 / 255)
