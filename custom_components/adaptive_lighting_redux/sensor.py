# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from .const import CONF_LIGHT_ENTITY_ID, SUBENTRY_TYPE_LIGHT
from .coordinator import AdaptiveLightingCoordinator
from .device_helpers import bind_to_light_device
from .dispatcher import ConfigUpdated, ControllerConfigUpdated, LightStateChanged, SleepModeChanged
from .switch import is_adaptation_enabled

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

    def _add_for_subentry(subentry: ConfigSubentry) -> None:
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        if entity_id:
            async_add_entities(
                [
                    ALStatusSensor(
                        hass=hass,
                        coordinator=coordinator,
                        light_entity_id=entity_id,
                        entry_id=entry.entry_id,
                        subentry_id=subentry.subentry_id,
                    )
                ],
                config_subentry_id=subentry.subentry_id,
            )

    coordinator.register_new_subentry_handler(_add_for_subentry)

    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            continue
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        if not entity_id:
            continue
        async_add_entities(
            [
                ALStatusSensor(
                    hass=hass,
                    coordinator=coordinator,
                    light_entity_id=entity_id,
                    entry_id=entry.entry_id,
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
        hass: HomeAssistant,
        coordinator: AdaptiveLightingCoordinator,
        light_entity_id: str,
        entry_id: str,
        subentry_id: str,
    ) -> None:
        self._hass = hass
        self._coordinator = coordinator
        self._light_entity_id = light_entity_id
        self._entry_id = entry_id
        self._subentry_id = subentry_id
        self._attr_unique_id = f"{subentry_id}_{_DESCRIPTION.key}"
        light_name = slugify(light_entity_id.removeprefix("light."))
        self.entity_id = f"sensor.alx_{light_name}"
        self._unsub_manual: Any = None

    async def async_added_to_hass(self) -> None:
        self._unsub_manual = self._coordinator.async_add_manual_state_listener(self.async_write_ha_state)
        bind_to_light_device(self._hass, self.entity_id, self._light_entity_id)

        dispatcher = self._coordinator.dispatcher
        self.async_on_remove(dispatcher.subscribe(SleepModeChanged, self._on_sleep_mode_changed))
        self.async_on_remove(dispatcher.subscribe(ConfigUpdated, self._on_config_updated))
        self.async_on_remove(dispatcher.subscribe(ControllerConfigUpdated, self._on_controller_config_updated))
        self.async_on_remove(dispatcher.subscribe(LightStateChanged, self._on_light_state_changed))

    def _on_sleep_mode_changed(self, event: SleepModeChanged) -> None:
        if event.entity_id == self._light_entity_id:
            self.async_write_ha_state()

    def _on_config_updated(self, event: ConfigUpdated) -> None:
        if event.entity_id == self._light_entity_id:
            self.async_write_ha_state()

    def _on_controller_config_updated(self, _event: ControllerConfigUpdated) -> None:
        self.async_write_ha_state()

    def _on_light_state_changed(self, event: LightStateChanged) -> None:
        if event.entity_id == self._light_entity_id:
            self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub_manual is not None:
            self._unsub_manual()
            self._unsub_manual = None

    @property
    def native_value(self) -> str:
        if not is_adaptation_enabled(self._hass, self._entry_id, self._subentry_id):
            return "disabled"
        light = self._coordinator.get_light(self._light_entity_id)
        if light is None or not light.is_on:
            return "idle"
        caps = light.capabilities
        if caps is not None and caps.is_onoff_only:
            return "unsupported"
        adapts_brightness = caps is None or caps.supports_brightness
        adapts_color = caps is None or caps.supports_color_temp
        if light.manual.all_manual:
            return "paused"
        adapting_brightness = adapts_brightness and not light.manual.brightness_manual
        adapting_color = adapts_color and not light.manual.color_manual
        if adapting_brightness and adapting_color:
            return "adapting_all"
        if adapting_brightness:
            return "adapting_brightness"
        if adapting_color:
            return "adapting_color"
        return "paused"

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        light = self._coordinator.get_light(self._light_entity_id)
        if light is None:
            return {"sleep_mode": False, "brightness_manual": False, "color_manual": False}
        return {
            "sleep_mode": light.sleep_mode,
            "brightness_manual": light.manual.brightness_manual,
            "color_manual": light.manual.color_manual,
            "control_mode": light.workaround.value,
            "control_mode_resolved": self._coordinator.light_controller.get_workaround_type(
                self._light_entity_id
            ).value,
        }
