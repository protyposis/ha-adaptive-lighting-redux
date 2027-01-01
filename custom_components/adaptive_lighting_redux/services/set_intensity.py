"""Set brightness intensity for attached lights, controllers and areas."""

import probatio
from homeassistant.components.switch.const import DATA_COMPONENT as SWITCH_COMPONENT
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from ..area_resolver import effective_area_id
from ..const import DOMAIN, SERVICE_SET_INTENSITY
from ..switch import ControllerSwitch
from ._targets import _get_controllers, _group_light_targets

_SCHEMA = probatio.Schema(
    {
        probatio.Optional("entity_id"): probatio.All(cv.ensure_list, [cv.entity_id]),
        probatio.Optional("area_id"): probatio.All(cv.ensure_list, [cv.string]),
        probatio.Required("intensity"): probatio.All(cv.positive_int, probatio.Range(max=100)),
    }
)


def async_register_set_intensity(hass: HomeAssistant, store: dict[str, object]) -> None:
    async def handle(call: ServiceCall) -> None:
        lights: list[str] = []
        controllers: list[str] = []
        switches = hass.data.get(SWITCH_COMPONENT)
        for entity_id in call.data.get("entity_id", []):
            if entity_id.startswith("light."):
                lights.append(entity_id)
            elif switches is not None and isinstance(switch := switches.get_entity(entity_id), ControllerSwitch):
                controllers.append(switch.entry_id)

        if areas := set(call.data.get("area_id", [])):
            lights.extend(
                entity_id
                for controller in _get_controllers(store).values()
                for entity_id in controller.managed_entity_ids
                if effective_area_id(hass, entity_id) in areas
            )
        for controller, targets in _group_light_targets(hass, store, lights, controllers):
            await controller.async_set_intensity(targets, call.data["intensity"])

    hass.services.async_register(DOMAIN, SERVICE_SET_INTENSITY, handle, schema=_SCHEMA)
