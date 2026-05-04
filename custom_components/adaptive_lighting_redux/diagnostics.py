# pyright: reportMissingImports=false
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .coordinator import AdaptiveLightingCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    coordinator: AdaptiveLightingCoordinator = entry.runtime_data
    lights: dict[str, Any] = {}
    for entity_id in coordinator.managed_entity_ids:
        light = coordinator.get_light(entity_id)
        if light is None:
            lights[entity_id] = {"managed": False}
            continue
        caps = light.capabilities
        lights[entity_id] = {
            "is_on": light.is_on,
            "sleep_mode": light.sleep_mode,
            "workaround": light.workaround.value,
            "manual": {
                "brightness_manual": light.manual.brightness_manual,
                "color_manual": light.manual.color_manual,
            },
            "capabilities": None
            if caps is None
            else {
                "supports_brightness": caps.supports_brightness,
                "supports_color_temp": caps.supports_color_temp,
                "is_onoff_only": caps.is_onoff_only,
            },
        }
    return {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "options": dict(entry.options),
        "lights": lights,
    }
