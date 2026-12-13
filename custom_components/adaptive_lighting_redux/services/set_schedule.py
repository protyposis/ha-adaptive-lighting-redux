"""Set wake and sleep schedules for controllers."""

from datetime import time

import probatio
from homeassistant.components.switch.const import DATA_COMPONENT as SWITCH_COMPONENT
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from ..const import _UNSET, DOMAIN, SERVICE_SET_SCHEDULE
from ..switch import ControllerSwitch
from ._targets import _get_controllers

_SET_SCHEDULE_SCHEMA = probatio.Schema(
    {
        probatio.Required("entity_id"): probatio.All(cv.ensure_list, [cv.entity_id]),
        probatio.Optional("wake_time"): probatio.Any(None, cv.time),
        probatio.Optional("sleep_time"): probatio.Any(None, cv.time),
        probatio.Optional("auto_sleep_mode"): probatio.Any(None, cv.boolean),
        probatio.Optional("permanent", default=False): cv.boolean,
    }
)


def async_register_set_schedule(hass: HomeAssistant, store: dict[str, object]) -> None:
    """Register the schedule action."""

    async def async_set_schedule(call: ServiceCall) -> None:
        raw_entity_ids: list[str] = list(call.data["entity_id"])
        wake_time: time | object | None = call.data.get("wake_time", _UNSET)
        sleep_time: time | object | None = call.data.get("sleep_time", _UNSET)
        auto_sleep_mode: bool | None = call.data.get("auto_sleep_mode")
        permanent: bool = bool(call.data.get("permanent", False))
        controllers = _get_controllers(store)
        owners = store.get("light_owners", {})
        owner_map = owners if isinstance(owners, dict) else {}

        seen_entry_ids: set[str] = set()
        switches = hass.data.get(SWITCH_COMPONENT)
        for entity_id in raw_entity_ids:
            entry_id = owner_map.get(entity_id)
            if entry_id is None and switches is not None:
                switch = switches.get_entity(entity_id)
                if isinstance(switch, ControllerSwitch):
                    entry_id = switch.entry_id
            if entry_id is None or entry_id in seen_entry_ids:
                continue
            controller = controllers.get(entry_id)
            if controller is None:
                continue
            seen_entry_ids.add(entry_id)
            try:
                await controller.async_set_schedule(
                    wake_time=wake_time,
                    sleep_time=sleep_time,
                    auto_sleep_mode=auto_sleep_mode,
                    permanent=permanent,
                )
            except OSError as err:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="schedule_save_failed") from err
        if not seen_entry_ids:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_managed_target")

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_SCHEDULE,
        async_set_schedule,
        schema=_SET_SCHEDULE_SCHEMA,
    )
