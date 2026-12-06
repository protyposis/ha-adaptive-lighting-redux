from __future__ import annotations

from collections.abc import Callable

from homeassistant.core import Event, EventStateChangedData, HomeAssistant, async_noop, callback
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
        name=title,
    )


@callback
def get_controller_device(device_reg: dr.DeviceRegistry, entry_id: str) -> dr.DeviceEntry | None:
    return device_reg.async_get_device_by_identifier((DOMAIN, entry_id), entry_id)


@callback
def _try_bind(hass: HomeAssistant, own_entity_id: str, light_entity_id: str) -> bool:
    entity_reg = er.async_get(hass)
    light_entry = entity_reg.async_get(light_entity_id)
    if light_entry is None or light_entry.device_id is None:
        return False
    entity_reg.async_update_entity(own_entity_id, device_id=light_entry.device_id)
    return True


@callback
def async_on_first_light_state(hass: HomeAssistant, entity_id: str, action: Callable[[], object]) -> Callable[[], None]:
    """Run on the first state change or cancel safely during unload."""
    unsub: Callable[[], None] | None = None

    @callback
    def cancel() -> None:
        nonlocal unsub
        if unsub is not None:
            unsub()
            unsub = None

    @callback
    def _on_light_state(_event: Event[EventStateChangedData]) -> None:
        if unsub is not None:
            cancel()
            action()

    unsub = async_track_state_change_event(hass, [entity_id], _on_light_state)
    return cancel


@callback
def bind_to_light_device(hass: HomeAssistant, own_entity_id: str, light_entity_id: str) -> Callable[[], None]:
    if _try_bind(hass, own_entity_id, light_entity_id):
        return async_noop
    return async_on_first_light_state(hass, light_entity_id, lambda: _try_bind(hass, own_entity_id, light_entity_id))
