"""Service handlers for Adaptive Lighting."""

# pyright: reportMissingImports=false
from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, SERVICE_APPLY, SERVICE_SET_MANUAL_CONTROL
from .group_expansion import expand_light_groups

if TYPE_CHECKING:
    from .controller import Controller

_CONTROLLERS = "controllers"

_APPLY_SCHEMA = vol.Schema(
    {
        vol.Optional("entity_id"): vol.All(cv.ensure_list, [cv.entity_id]),
    }
)

_SET_MANUAL_CONTROL_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): vol.All(cv.ensure_list, [cv.entity_id]),
        vol.Required("manual_control"): cv.boolean,
    }
)


def async_add_controller(hass: HomeAssistant, controller: Controller) -> None:
    """Add a controller to the service registry."""
    store = hass.data.setdefault(DOMAIN, {})
    controllers: dict[str, Controller] = store.setdefault(_CONTROLLERS, {})
    controllers[controller.entry_id] = controller


async def async_register_services(hass: HomeAssistant) -> None:
    """Register domain services. Safe to call multiple times."""
    if hass.services.has_service(DOMAIN, SERVICE_APPLY):
        return

    store = hass.data.setdefault(DOMAIN, {})

    async def async_handle_apply(call: ServiceCall) -> None:
        entity_ids = list(call.data.get("entity_id") or [])
        if entity_ids:
            grouped = _group_entity_ids_by_owner(store, entity_ids, hass)
            controllers = _get_controllers(store)
            for entry_id, target_entity_ids in grouped.items():
                target_controller = controllers.get(entry_id)
                if target_controller is None:
                    continue
                await target_controller.async_refresh(target_entity_ids)
            return

        for target_controller in _get_controllers(store).values():
            await target_controller.async_refresh()

    async def async_handle_set_manual_control(call: ServiceCall) -> None:
        entity_ids = list(call.data["entity_id"])
        manual_control = bool(call.data["manual_control"])
        grouped = _group_entity_ids_by_owner(store, entity_ids, hass)
        controllers = _get_controllers(store)
        for entry_id, target_entity_ids in grouped.items():
            target_controller = controllers.get(entry_id)
            if target_controller is None:
                continue
            await target_controller.async_set_manual_control(
                target_entity_ids,
                manual_control,
            )

    hass.services.async_register(
        DOMAIN,
        SERVICE_APPLY,
        async_handle_apply,
        schema=_APPLY_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        async_handle_set_manual_control,
        schema=_SET_MANUAL_CONTROL_SCHEMA,
    )


async def async_unload_services(hass: HomeAssistant) -> None:
    """Remove registered Adaptive Lighting services."""
    if hass.services.has_service(DOMAIN, SERVICE_APPLY):
        hass.services.async_remove(DOMAIN, SERVICE_APPLY)
    if hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL):
        hass.services.async_remove(DOMAIN, SERVICE_SET_MANUAL_CONTROL)


def _async_remove_controller(hass: HomeAssistant, controller: Controller) -> bool:
    """Remove a controller and return True when no controllers remain."""
    store = hass.data.setdefault(DOMAIN, {})
    controllers: dict[str, Controller] = store.setdefault(_CONTROLLERS, {})
    controllers.pop(controller.entry_id, None)
    return not controllers


def _group_entity_ids(
    controllers: Iterable[Controller],
    entity_ids: list[str],
) -> list[tuple[Controller, list[str]]]:
    """Map entity IDs to the controllers that manage them."""
    grouped: list[tuple[Controller, list[str]]] = []
    wanted = set(entity_ids)
    for controller in controllers:
        controller_entity_ids = [
            entity_id for entity_id in controller.managed_entity_ids if not wanted or entity_id in wanted
        ]
        if controller_entity_ids:
            grouped.append((controller, controller_entity_ids))
    return grouped


def _group_entity_ids_by_owner(
    store: dict[str, object],
    entity_ids: list[str],
    hass: HomeAssistant,
) -> dict[str, list[str]]:
    """Expand light groups and bucket entity IDs by owning controller."""
    owners = store.get("light_owners", {})
    owner_map = owners if isinstance(owners, dict) else {}

    grouped: dict[str, list[str]] = {}
    for entity_id in expand_light_groups(hass, entity_ids):
        entry_id = owner_map.get(entity_id)
        if entry_id is None:
            continue
        grouped.setdefault(entry_id, []).append(entity_id)
    return grouped


def _get_controllers(store: dict[str, object]) -> dict[str, Controller]:
    controllers = store.get(_CONTROLLERS, {})
    return controllers if isinstance(controllers, dict) else {}
