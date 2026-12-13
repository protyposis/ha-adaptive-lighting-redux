"""Set manual control for attached lights."""

import probatio
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from ..const import DOMAIN, SERVICE_SET_MANUAL_CONTROL
from ._targets import _resolve_light_targets

_SET_MANUAL_CONTROL_SCHEMA = probatio.Schema(
    {
        probatio.Optional("entity_id"): probatio.All(cv.ensure_list, [cv.entity_id]),
        probatio.Optional("controller_id"): probatio.All(cv.ensure_list, [cv.string]),
        probatio.Required("manual_control"): cv.boolean,
    }
)


def async_register_set_manual_control(hass: HomeAssistant, store: dict[str, object]) -> None:
    """Register the manual-control action."""

    async def async_handle_set_manual_control(call: ServiceCall) -> None:
        manual_control = bool(call.data["manual_control"])
        for controller, entity_ids in _resolve_light_targets(hass, store, call):
            await controller.async_set_manual_control(entity_ids, manual_control)

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        async_handle_set_manual_control,
        schema=_SET_MANUAL_CONTROL_SCHEMA,
    )
