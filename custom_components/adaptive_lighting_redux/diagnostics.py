# pyright: reportMissingImports=false
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import ENTRY_TYPE_SIMULATED
from .controller import Controller


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
        return {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "entry_type": ENTRY_TYPE_SIMULATED,
            "simulated_devices": list(entry.data.get("simulated_devices", [])),
        }
    controller: Controller | None = getattr(entry, "runtime_data", None)
    if controller is None:
        return {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "error": "controller_not_initialized",
            "options": dict(entry.options),
        }
    lights: dict[str, Any] = {}
    for entity_id in controller.managed_entity_ids:
        light = controller.get_light(entity_id)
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
