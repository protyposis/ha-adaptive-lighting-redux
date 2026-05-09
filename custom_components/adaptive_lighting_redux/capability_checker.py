"""
CapabilityChecker: detects what a light entity can do.

Pure data model (LightCapabilities) is HA-free and unit-testable.
The HA-dependent check() method is thin and easily mockable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


# ── Light color mode constants (mirrors HA ColorMode enum as strings) ─────────
# We replicate as strings so the pure data model has no HA dependency.
CM_UNKNOWN = "unknown"
CM_ONOFF = "onoff"
CM_BRIGHTNESS = "brightness"
CM_COLOR_TEMP = "color_temp"
CM_HS = "hs"
CM_XY = "xy"
CM_RGB = "rgb"
CM_RGBW = "rgbw"
CM_RGBWW = "rgbww"
CM_WHITE = "white"

# Modes that imply color control
COLOR_MODES = {CM_HS, CM_XY, CM_RGB, CM_RGBW, CM_RGBWW}
# Modes that imply brightness control (all except onoff)
BRIGHTNESS_MODES = {CM_BRIGHTNESS, CM_COLOR_TEMP, CM_HS, CM_XY, CM_RGB, CM_RGBW, CM_RGBWW, CM_WHITE}


def _coerce_kelvin(raw: object) -> int | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw > 0 else None
    if isinstance(raw, float):
        return int(raw) if raw > 0 else None
    return None


@dataclass(frozen=True)
class LightCapabilities:
    """
    Detected capabilities of a single light entity.

    Derived from the light's supported_color_modes attribute.
    All fields are pure Python — no HA types.
    """

    entity_id: str
    supported_color_modes: frozenset[str] = field(default_factory=frozenset)
    min_color_temp_kelvin: int | None = None
    max_color_temp_kelvin: int | None = None

    @classmethod
    def from_state_attributes(cls, entity_id: str, attributes: dict[str, object]) -> LightCapabilities:
        """
        Build from HA state attributes dict.

        Args:
            entity_id: The light entity ID.
            attributes: The state.attributes dict from HA (or a mock dict in tests).
        """

        raw = attributes.get("supported_color_modes") or []
        modes: list[object] = list(raw) if isinstance(raw, (list, tuple, frozenset, set)) else []
        return cls(
            entity_id=entity_id,
            supported_color_modes=frozenset(str(m) for m in modes),
            min_color_temp_kelvin=_coerce_kelvin(attributes.get("min_color_temp_kelvin")),
            max_color_temp_kelvin=_coerce_kelvin(attributes.get("max_color_temp_kelvin")),
        )

    @property
    def supports_brightness(self) -> bool:
        """True if the light supports brightness control."""
        return bool(self.supported_color_modes & BRIGHTNESS_MODES)

    @property
    def supports_color_temp(self) -> bool:
        """
        True if the light supports color temperature.

        Includes lights without native ``color_temp`` mode but with any color
        mode (RGB/RGBW/RGBWW/HS/XY): HA's ``light`` component emulates
        ``color_temp_kelvin`` for those by converting to ``rgbww_color`` or
        ``hs_color`` internally (see ``components/light/__init__.py``).
        """
        return CM_COLOR_TEMP in self.supported_color_modes or self.supports_color

    @property
    def supports_color(self) -> bool:
        """True if the light supports color (HS/RGB/XY etc.)."""
        return bool(self.supported_color_modes & COLOR_MODES)

    @property
    def is_onoff_only(self) -> bool:
        """True if the light only supports on/off (no brightness, no color)."""
        return self.supported_color_modes == frozenset({CM_ONOFF}) or not self.supported_color_modes

    def adaptation_hints(self) -> dict[str, str]:
        """
        Return human-readable hints for UI display (why a setting is disabled).

        Returns a dict of {setting_name: reason_string} for unsupported settings.
        """

        hints: dict[str, str] = {}
        if not self.supports_brightness:
            hints["brightness"] = "This light does not support brightness control."
        if not self.supports_color_temp:
            hints["color_temperature"] = "This light does not support color temperature."
        if not self.supports_color:
            hints["color"] = "This light does not support color control."
        return hints


class CapabilityChecker:
    """
    Fetches and caches LightCapabilities for light entities.

    The cache is invalidated when the entity's state changes (controller calls refresh).
    """

    def __init__(self) -> None:
        self._cache: dict[str, LightCapabilities] = {}

    def get_cached(self, entity_id: str) -> LightCapabilities | None:
        """Return cached capabilities, or None if not yet fetched."""
        return self._cache.get(entity_id)

    def update_from_attributes(self, entity_id: str, attributes: dict[str, object]) -> LightCapabilities:
        """
        Update cache from a state attributes dict.

        Called by the controller when a state change arrives.
        """

        caps = LightCapabilities.from_state_attributes(entity_id, attributes)
        self._cache[entity_id] = caps
        return caps

    def remove(self, entity_id: str) -> None:
        """Remove entity from cache (e.g. when subentry is deleted)."""
        self._cache.pop(entity_id, None)

    async def async_fetch(self, hass: HomeAssistant, entity_id: str) -> LightCapabilities | None:
        """
        Fetch capabilities directly from HA state.

        Returns None if the entity doesn't exist or has no state.
        """

        state = hass.states.get(entity_id)
        if state is None:
            return None
        caps = self.update_from_attributes(entity_id, state.attributes)
        return caps
