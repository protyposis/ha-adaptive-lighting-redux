# pyright: reportMissingImports=false
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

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
    subentries = {
        subentry_id: {
            "subentry_type": subentry.subentry_type,
            "title": subentry.title,
            "data": dict(subentry.data),
        }
        for subentry_id, subentry in entry.subentries.items()
    }
    base: dict[str, Any] = {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "data": dict(entry.data),
        "options": dict(entry.options),
        "subentries": subentries,
    }
    if controller is None:
        base["error"] = "controller_not_initialized"
        return base
    base["now"] = dt_util.utcnow().isoformat()
    try:
        base["sun_elevation_deg"] = await controller.async_get_current_sun_elevation_deg()
    except Exception as exc:
        base["sun_elevation_deg_error"] = str(exc)
    solar_events = await controller._async_get_solar_events()
    if solar_events is not None:
        base["solar_events"] = {
            "dawn": solar_events.dawn.isoformat(),
            "sunrise": solar_events.sunrise.isoformat(),
            "noon": solar_events.noon.isoformat(),
            "sunset": solar_events.sunset.isoformat(),
            "dusk": solar_events.dusk.isoformat(),
            "visible_sunrise": solar_events.visible_sunrise.isoformat() if solar_events.visible_sunrise else None,
            "visible_sunset": solar_events.visible_sunset.isoformat() if solar_events.visible_sunset else None,
        }
    lights: dict[str, Any] = {}
    for entity_id in controller.managed_entity_ids:
        light = controller.get_light(entity_id)
        if light is None:
            lights[entity_id] = {"managed": False}
            continue
        caps = light.capabilities
        try:
            adaptive_values = await controller.async_get_current_adaptive_values(entity_id)
        except Exception:
            adaptive_values = None
        lights[entity_id] = {
            "is_on": light.is_on,
            "sleep_mode": light.sleep_mode,
            "workaround": light.workaround.value,
            "workaround_resolved": controller.light_controller.get_workaround_type(entity_id).value,
            "adaptive_brightness_pct": adaptive_values.brightness_pct if adaptive_values else None,
            "adaptive_color_temp_kelvin": adaptive_values.color_temp_kelvin if adaptive_values else None,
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
    base["lights"] = lights
    return base
