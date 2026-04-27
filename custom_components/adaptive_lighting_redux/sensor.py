# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_LIGHT_ENTITY_ID, SUBENTRY_TYPE_LIGHT
from .coordinator import AdaptiveLightingCoordinator

type ALConfigEntry = ConfigEntry[AdaptiveLightingCoordinator]

_DESCRIPTION = SensorEntityDescription(
    key="al_status",
    translation_key="al_status",
    entity_category=EntityCategory.DIAGNOSTIC,
    icon="mdi:theme-light-dark",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ALConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator: AdaptiveLightingCoordinator = entry.runtime_data
    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            continue
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        if not entity_id:
            continue
        async_add_entities(
            [
                ALStatusSensor(
                    coordinator=coordinator,
                    light_entity_id=entity_id,
                    subentry_id=subentry.subentry_id,
                )
            ],
            config_subentry_id=subentry.subentry_id,
        )


class ALStatusSensor(SensorEntity):
    entity_description = _DESCRIPTION
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        *,
        coordinator: AdaptiveLightingCoordinator,
        light_entity_id: str,
        subentry_id: str,
    ) -> None:
        self._coordinator = coordinator
        self._light_entity_id = light_entity_id
        self._attr_unique_id = f"{subentry_id}_{_DESCRIPTION.key}"
        self._unsub_manual: Any = None

    async def async_added_to_hass(self) -> None:
        self._unsub_manual = self._coordinator.async_add_manual_state_listener(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub_manual is not None:
            self._unsub_manual()
            self._unsub_manual = None

    @property
    def native_value(self) -> str:
        manual = self._coordinator.manual_tracker.get_state(self._light_entity_id)
        sleep = self._coordinator._sleep_modes.get(self._light_entity_id, False)
        if sleep:
            return "sleep"
        if manual.all_manual:
            return "manual"
        if manual.brightness_manual:
            return "manual_color_only"
        if manual.color_manual:
            return "manual_brightness_only"
        return "adapting"

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        manual = self._coordinator.manual_tracker.get_state(self._light_entity_id)
        return {
            "sleep_mode": self._coordinator._sleep_modes.get(self._light_entity_id, False),
            "brightness_manual": manual.brightness_manual,
            "color_manual": manual.color_manual,
        }
