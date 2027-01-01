"""Restored intensity control for each attached light."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_LIGHT_ENTITY_ID, SUBENTRY_TYPE_LIGHT
from .device_helpers import bind_to_light_device
from .dispatcher import IntensityChanged

if TYPE_CHECKING:
    from . import AdaptiveLightingConfigEntry
    from .managed_light import ManagedLight

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: AdaptiveLightingConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    controller = entry.runtime_data

    def add_light(subentry: ConfigSubentry) -> None:
        if subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            return
        light = controller.get_light(subentry.data.get(CONF_LIGHT_ENTITY_ID, ""))
        if light is not None:
            async_add_entities(
                [IntensityNumber(entry, subentry.subentry_id, light)], config_subentry_id=subentry.subentry_id
            )

    controller.register_new_subentry_handler(add_light)
    for subentry in entry.subentries.values():
        add_light(subentry)


class IntensityNumber(RestoreNumber):
    _attr_has_entity_name = True
    _attr_translation_key = "intensity"
    _attr_should_poll = False
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, entry: AdaptiveLightingConfigEntry, subentry_id: str, light: ManagedLight) -> None:
        self._controller = entry.runtime_data
        self._light = light
        self._attr_unique_id = f"{subentry_id}_intensity"

    @property
    def native_value(self) -> int:
        return self._light.intensity

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None and 0 <= last.native_value <= 100:
            self._controller.set_light_intensity(self._light, round(last.native_value))
        self.async_on_remove(self._controller.dispatcher.subscribe(IntensityChanged, self._on_intensity_changed))
        self.async_on_remove(bind_to_light_device(self.hass, self.entity_id, self._light.entity_id))

    def _on_intensity_changed(self, event: IntensityChanged) -> None:
        if event.entity_id == self._light.entity_id:
            self.async_write_ha_state()

    async def async_set_native_value(self, value: float) -> None:
        await self._controller.async_set_intensity([self._light.entity_id], round(value))
