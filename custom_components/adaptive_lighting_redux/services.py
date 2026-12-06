"""Service handlers for Adaptive Lighting."""

from __future__ import annotations

from datetime import time
from typing import TYPE_CHECKING

import probatio
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from .const import _UNSET, CONTROLLER_SWITCH_ID_SUFFIX, DOMAIN, SERVICE_SET_MANUAL_CONTROL, SERVICE_SET_SCHEDULE
from .group_expansion import expand_light_groups

if TYPE_CHECKING:
    from .controller import Controller

_CONTROLLERS = "controllers"

_SET_MANUAL_CONTROL_SCHEMA = probatio.Schema(
    {
        probatio.Optional("entity_id"): probatio.All(cv.ensure_list, [cv.entity_id]),
        probatio.Optional("controller_id"): probatio.All(cv.ensure_list, [cv.string]),
        probatio.Required("manual_control"): cv.boolean,
    }
)

_SET_SCHEDULE_SCHEMA = probatio.Schema(
    {
        probatio.Required("entity_id"): probatio.All(cv.ensure_list, [cv.entity_id]),
        probatio.Optional("wake_time"): probatio.Any(None, cv.time),
        probatio.Optional("sleep_time"): probatio.Any(None, cv.time),
        probatio.Optional("auto_sleep_mode"): probatio.Any(None, cv.boolean),
        probatio.Optional("permanent", default=False): cv.boolean,
    }
)


def async_add_controller(hass: HomeAssistant, controller: Controller) -> None:
    """Add a controller to the service registry."""
    store = hass.data.setdefault(DOMAIN, {})
    controllers: dict[str, Controller] = store.setdefault(_CONTROLLERS, {})
    controllers[controller.entry_id] = controller


async def async_register_services(hass: HomeAssistant) -> None:
    """Register domain services. Safe to call multiple times."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL):
        return

    store = hass.data.setdefault(DOMAIN, {})

    async def async_handle_set_manual_control(call: ServiceCall) -> None:
        raw_entity_ids = call.data.get("entity_id")
        raw_controller_ids = call.data.get("controller_id")
        if not raw_entity_ids and not raw_controller_ids:
            raise ServiceValidationError("set_manual_control requires at least one of entity_id or controller_id")
        manual_control = bool(call.data["manual_control"])
        controllers = _get_controllers(store)

        grouped: dict[str, list[str]] = {}

        if raw_entity_ids:
            entity_ids = list(raw_entity_ids)
            owners = store.get("light_owners", {})
            owner_map = owners if isinstance(owners, dict) else {}
            for entity_id in expand_light_groups(hass, entity_ids):
                entry_id = owner_map.get(entity_id)
                if entry_id is None:
                    continue
                grouped.setdefault(entry_id, []).append(entity_id)

        if raw_controller_ids:
            for entry_id in raw_controller_ids:
                controller = controllers.get(entry_id)
                if controller is None:
                    continue
                bucket = grouped.setdefault(entry_id, [])
                seen = set(bucket)
                for entity_id in controller.managed_entity_ids:
                    if entity_id not in seen:
                        bucket.append(entity_id)
                        seen.add(entity_id)

        applied = False
        for entry_id, target_entity_ids in grouped.items():
            target_controller = controllers.get(entry_id)
            if target_controller is None or not target_entity_ids:
                continue
            await target_controller.async_set_manual_control(
                target_entity_ids,
                manual_control,
            )
            applied = True
        if not applied:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_managed_target")

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        async_handle_set_manual_control,
        schema=_SET_MANUAL_CONTROL_SCHEMA,
    )

    async def async_set_schedule(call: ServiceCall) -> None:
        raw_entity_ids: list[str] = list(call.data["entity_id"])
        wake_time: time | None | object = call.data.get("wake_time", _UNSET)
        sleep_time: time | None | object = call.data.get("sleep_time", _UNSET)
        auto_sleep_mode: bool | None = call.data.get("auto_sleep_mode")
        permanent: bool = bool(call.data.get("permanent", False))
        controllers = _get_controllers(store)
        owners = store.get("light_owners", {})
        owner_map = owners if isinstance(owners, dict) else {}

        seen_entry_ids: set[str] = set()
        for entity_id in raw_entity_ids:
            entry_id = owner_map.get(entity_id)
            if entry_id is None and entity_id.startswith("switch."):
                entity = er.async_get(hass).async_get(entity_id)
                if (
                    entity is not None
                    and entity.platform == DOMAIN
                    and entity.config_entry_id is not None
                    and entity.unique_id == entity.config_entry_id + CONTROLLER_SWITCH_ID_SUFFIX
                ):
                    entry_id = entity.config_entry_id
            if entry_id is None or entry_id in seen_entry_ids:
                continue
            controller = controllers.get(entry_id)
            if controller is None:
                continue
            seen_entry_ids.add(entry_id)
            await controller.async_set_schedule(
                wake_time=wake_time,
                sleep_time=sleep_time,
                auto_sleep_mode=auto_sleep_mode,
                permanent=permanent,
            )
        if not seen_entry_ids:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_managed_target")

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_SCHEDULE,
        async_set_schedule,
        schema=_SET_SCHEDULE_SCHEMA,
    )


async def async_unload_services(hass: HomeAssistant) -> None:
    """Remove registered Adaptive Lighting services."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL):
        hass.services.async_remove(DOMAIN, SERVICE_SET_MANUAL_CONTROL)
    if hass.services.has_service(DOMAIN, SERVICE_SET_SCHEDULE):
        hass.services.async_remove(DOMAIN, SERVICE_SET_SCHEDULE)


def _async_remove_controller(hass: HomeAssistant, controller: Controller) -> bool:
    """Remove a controller and return True when no controllers remain."""
    store = hass.data.setdefault(DOMAIN, {})
    controllers: dict[str, Controller] = store.setdefault(_CONTROLLERS, {})
    controllers.pop(controller.entry_id, None)
    return not controllers


def _get_controllers(store: dict[str, object]) -> dict[str, Controller]:
    controllers = store.get(_CONTROLLERS, {})
    return controllers if isinstance(controllers, dict) else {}
