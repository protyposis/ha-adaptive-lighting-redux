# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false
from __future__ import annotations

from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_track_state_change_event

from .const import DOMAIN

_MANUFACTURER = "Adaptive Lighting Redux"
_MODEL_CONTROLLER = "Adaptive Lighting Controller"


def controller_device_info(entry_id: str, title: str) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        manufacturer=_MANUFACTURER,
        model=_MODEL_CONTROLLER,
        name=f"{title} Light Adaptation Controller",
    )


@callback
def _try_bind(hass: HomeAssistant, own_entity_id: str, light_entity_id: str) -> bool:
    entity_reg = er.async_get(hass)
    light_entry = entity_reg.async_get(light_entity_id)
    if light_entry is None or light_entry.device_id is None:
        return False
    entity_reg.async_update_entity(own_entity_id, device_id=light_entry.device_id)
    return True


def bind_to_light_device(hass: HomeAssistant, own_entity_id: str, light_entity_id: str) -> None:
    if _try_bind(hass, own_entity_id, light_entity_id):
        return

    @callback
    def _on_light_state(_event: Event[Any]) -> None:
        remove_listener()
        _try_bind(hass, own_entity_id, light_entity_id)

    remove_listener = async_track_state_change_event(hass, [light_entity_id], _on_light_state)


@callback
def _try_attach_subentry(hass: HomeAssistant, entry_id: str, subentry_id: str, light_entity_id: str) -> bool:
    entity_reg = er.async_get(hass)
    light_entry = entity_reg.async_get(light_entity_id)
    if light_entry is None or light_entry.device_id is None:
        return False
    device_reg = dr.async_get(hass)
    if device_reg.async_get(light_entry.device_id) is None:
        return False
    device_reg.async_update_device(
        light_entry.device_id,
        add_config_entry_id=entry_id,
        add_config_subentry_id=subentry_id,
    )
    return True


def attach_subentry_to_light_device(hass: HomeAssistant, entry_id: str, subentry_id: str, light_entity_id: str) -> None:
    if _try_attach_subentry(hass, entry_id, subentry_id, light_entity_id):
        return

    @callback
    def _on_light_state(_event: Event[Any]) -> None:
        remove_listener()
        _try_attach_subentry(hass, entry_id, subentry_id, light_entity_id)

    remove_listener = async_track_state_change_event(hass, [light_entity_id], _on_light_state)
