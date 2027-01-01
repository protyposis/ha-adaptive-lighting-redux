"""Controller registry and attached-light target resolution for actions."""

from __future__ import annotations

from typing import TYPE_CHECKING

import probatio
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from ..const import DOMAIN
from ..group_expansion import expand_light_groups

if TYPE_CHECKING:
    from ..controller import Controller

_CONTROLLERS = "controllers"

_LIGHT_TARGET_FIELDS = {
    probatio.Optional("entity_id"): probatio.All(cv.ensure_list, [cv.entity_id]),
    probatio.Optional("controller_id"): probatio.All(cv.ensure_list, [cv.string]),
}


def async_add_controller(hass: HomeAssistant, controller: Controller) -> None:
    """Add a controller to the service registry."""
    store = hass.data.setdefault(DOMAIN, {})
    controllers: dict[str, Controller] = store.setdefault(_CONTROLLERS, {})
    controllers[controller.entry_id] = controller


def _async_remove_controller(hass: HomeAssistant, controller: Controller) -> bool:
    """Remove a controller and return True when no controllers remain."""
    store = hass.data.setdefault(DOMAIN, {})
    controllers: dict[str, Controller] = store.setdefault(_CONTROLLERS, {})
    controllers.pop(controller.entry_id, None)
    return not controllers


def _get_controllers(store: dict[str, object]) -> dict[str, Controller]:
    controllers = store.get(_CONTROLLERS, {})
    return controllers if isinstance(controllers, dict) else {}


def _resolve_light_targets(
    hass: HomeAssistant, store: dict[str, object], call: ServiceCall
) -> list[tuple[Controller, list[str]]]:
    entity_ids: list[str] = call.data.get("entity_id", [])
    controller_ids: list[str] = call.data.get("controller_id", [])
    if not entity_ids and not controller_ids:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="manual_control_target_required")

    return _group_light_targets(hass, store, entity_ids, controller_ids)


def _group_light_targets(
    hass: HomeAssistant, store: dict[str, object], entity_ids: list[str], controller_ids: list[str]
) -> list[tuple[Controller, list[str]]]:
    controllers = _get_controllers(store)
    grouped: dict[str, dict[str, None]] = {}
    owners = store.get("light_owners", {})
    owner_map = owners if isinstance(owners, dict) else {}
    for entity_id in expand_light_groups(hass, entity_ids):
        entry_id = owner_map.get(entity_id, "")
        if entry_id in controllers:
            grouped.setdefault(entry_id, {})[entity_id] = None

    for entry_id in controller_ids:
        if (controller := controllers.get(entry_id)) is not None and (attached := controller.managed_entity_ids):
            grouped.setdefault(entry_id, {}).update(dict.fromkeys(attached))

    if not grouped:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_managed_target")
    return [(controllers[entry_id], list(lights)) for entry_id, lights in grouped.items()]
