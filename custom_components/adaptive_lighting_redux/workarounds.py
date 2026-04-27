"""
Bulb workaround plugins for Adaptive Lighting Redux.

Each workaround implements the WorkaroundPlugin protocol.
The LightController selects the appropriate plugin per light based on
the subentry's WorkaroundType config.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import WorkaroundType

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


class _ServicesLike(Protocol):
    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, object] | None = None,
        *,
        blocking: bool = False,
    ) -> None: ...


class _HassLike(Protocol):
    services: _ServicesLike


def resolve_workaround_type(hass: HomeAssistant, entity_id: str) -> WorkaroundType:
    """Detect the correct WorkaroundType for a light entity from its device info.

    Checks device manufacturer and model from the HA device registry.
    Returns TRADFRI when both manufacturer and model contain "ikea" and "tradfri"
    (case-insensitive). Returns NONE for anything else or when device info is
    unavailable.
    """
    entity_entry = er.async_get(hass).async_get(entity_id)
    if entity_entry is None or entity_entry.device_id is None:
        return WorkaroundType.NONE

    device = dr.async_get(hass).async_get(entity_entry.device_id)
    if device is None:
        return WorkaroundType.NONE

    manufacturer = (device.manufacturer or "").lower()
    model = (device.model or "").lower()
    combined = f"{manufacturer} {model}"

    if "ikea" in combined and "tradfri" in combined:
        return WorkaroundType.TRADFRI

    return WorkaroundType.NONE


@runtime_checkable
class WorkaroundPlugin(Protocol):
    """Protocol that all workaround plugins must implement."""

    workaround_type: WorkaroundType

    async def async_apply(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        """
        Apply the turn_on call with workaround.

        Implementations call hass.services.async_call() as needed.
        """


class NoWorkaround:
    """Default: send a single light.turn_on call."""

    workaround_type = WorkaroundType.NONE

    async def async_apply(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        data = {"entity_id": entity_id, **service_data}
        await hass.services.async_call("light", "turn_on", data, blocking=False)


class TradfriWorkaround:
    """
    IKEA Tradfri workaround: send brightness and color/temp as separate sequential calls.

    Some Tradfri bulbs don't support combining brightness + color temperature
    in a single command (can_combine_commands=False at the gateway level).
    Sending them separately ensures both are applied reliably.
    """

    workaround_type = WorkaroundType.TRADFRI

    def __init__(self, split_delay_ms: int = 50) -> None:
        """
        Args:
            split_delay_ms: Delay in milliseconds between brightness and color commands.
        """
        self._split_delay_ms = split_delay_ms

    async def async_apply(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        """Send brightness first, then color/temp, with a small delay between."""
        BRIGHTNESS_KEYS = {"brightness", "brightness_pct"}
        COLOR_KEYS = {
            "color_temp_kelvin",
            "color_temp",
            "hs_color",
            "rgb_color",
            "rgbw_color",
            "rgbww_color",
            "xy_color",
        }

        brightness_data = {k: v for k, v in service_data.items() if k in BRIGHTNESS_KEYS}
        color_data = {k: v for k, v in service_data.items() if k in COLOR_KEYS}
        # Pass-through keys (transition, effect, flash) go in both if present
        passthrough = {k: v for k, v in service_data.items() if k not in BRIGHTNESS_KEYS and k not in COLOR_KEYS}

        base = {"entity_id": entity_id, **passthrough}

        if brightness_data and color_data:
            # Send brightness first
            await hass.services.async_call("light", "turn_on", {**base, **brightness_data}, blocking=False)
            if self._split_delay_ms > 0:
                await asyncio.sleep(self._split_delay_ms / 1000)
            # Then color/temp
            await hass.services.async_call("light", "turn_on", {**base, **color_data}, blocking=False)
        else:
            # No split needed — single combined call
            await hass.services.async_call("light", "turn_on", {**base, **service_data}, blocking=False)


# ── Registry ──────────────────────────────────────────────────────────────────

_WORKAROUND_REGISTRY: dict[WorkaroundType, type] = {
    WorkaroundType.NONE: NoWorkaround,
    WorkaroundType.TRADFRI: TradfriWorkaround,
}


def get_workaround(workaround_type: WorkaroundType, **kwargs: object) -> WorkaroundPlugin:
    """
    Instantiate the appropriate workaround plugin.

    Args:
        workaround_type: Which workaround to use.
        **kwargs: Passed to the plugin constructor (e.g. split_delay_ms for Tradfri).
    """
    cls = _WORKAROUND_REGISTRY.get(workaround_type, NoWorkaround)
    return cls(**kwargs) if kwargs and cls is not NoWorkaround else cls()
