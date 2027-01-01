from __future__ import annotations

import logging
from typing import TYPE_CHECKING, cast

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import CONF_LIGHT_ENTITY_ID, DOMAIN, SUBENTRY_TYPE_CONTROLLER, SUBENTRY_TYPE_LIGHT
from .device_helpers import bind_to_light_device, controller_device_info
from .dispatcher import ControllerEnabledChanged, IntensityChanged, SleepModeChanged

if TYPE_CHECKING:
    from . import AdaptiveLightingConfigEntry

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

_CONTROLLER_ENABLED_KEY = "controller_enabled"
_LIGHT_ENABLED_KEY = "light_enabled"

_CONTROLLER_DESCRIPTION = SwitchEntityDescription(
    key="controller",
    translation_key="controller",
    entity_category=EntityCategory.CONFIG,
)

_LIGHT_DESCRIPTION = SwitchEntityDescription(
    key="light",
    translation_key="light",
    entity_category=EntityCategory.CONFIG,
)

_SLEEP_MODE_DESCRIPTION = SwitchEntityDescription(
    key="sleep_mode",
    translation_key="sleep_mode",
    entity_category=EntityCategory.CONFIG,
)


def _enabled_states(hass: HomeAssistant, key: str) -> dict[str, bool]:
    return cast("dict[str, bool]", hass.data.setdefault(DOMAIN, {}).setdefault(key, {}))


def is_controller_enabled(hass: HomeAssistant, entry_id: str) -> bool:
    return _enabled_states(hass, _CONTROLLER_ENABLED_KEY).get(entry_id, True)


def is_light_enabled(hass: HomeAssistant, subentry_id: str) -> bool:
    return _enabled_states(hass, _LIGHT_ENABLED_KEY).get(subentry_id, True)


def is_adaptation_enabled(hass: HomeAssistant, entry_id: str, subentry_id: str) -> bool:
    return is_controller_enabled(hass, entry_id) and is_light_enabled(hass, subentry_id)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdaptiveLightingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    controller = entry.runtime_data

    def _add_for_subentry(subentry: ConfigSubentry) -> None:
        light_entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        if light_entity_id:
            async_add_entities(
                [
                    LightSwitch(
                        hass=hass, entry=entry, subentry_id=subentry.subentry_id, light_entity_id=light_entity_id
                    )
                ],
                config_subentry_id=subentry.subentry_id,
            )

    controller.register_new_subentry_handler(_add_for_subentry)

    controller_subentry = next(
        (s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_CONTROLLER), None
    )
    controller_subentry_id = controller_subentry.subentry_id if controller_subentry else None
    async_add_entities(
        [ControllerSwitch(hass, entry), SleepModeSwitch(hass, entry)],
        config_subentry_id=controller_subentry_id,
    )

    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            continue
        light_entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        if light_entity_id:
            async_add_entities(
                [
                    LightSwitch(
                        hass=hass,
                        entry=entry,
                        subentry_id=subentry.subentry_id,
                        light_entity_id=light_entity_id,
                    )
                ],
                config_subentry_id=subentry.subentry_id,
            )


class ControllerSwitch(RestoreEntity, SwitchEntity):
    entity_description = _CONTROLLER_DESCRIPTION
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: AdaptiveLightingConfigEntry) -> None:
        self._hass = hass
        self._controller = entry.runtime_data
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"{entry.entry_id}_controller"
        self._attr_device_info = controller_device_info(entry.entry_id, entry.title)

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        enabled = last.state != "off" if last is not None else True
        controllers = _enabled_states(self._hass, _CONTROLLER_ENABLED_KEY)
        controllers[self._entry_id] = enabled
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return is_controller_enabled(self._hass, self._entry_id)

    async def async_turn_on(self, **kwargs: object) -> None:
        controllers = _enabled_states(self._hass, _CONTROLLER_ENABLED_KEY)
        controllers[self._entry_id] = True
        self.async_write_ha_state()
        self._controller.dispatcher.dispatch(ControllerEnabledChanged())

    async def async_turn_off(self, **kwargs: object) -> None:
        controllers = _enabled_states(self._hass, _CONTROLLER_ENABLED_KEY)
        controllers[self._entry_id] = False
        self.async_write_ha_state()
        self._controller.dispatcher.dispatch(ControllerEnabledChanged())

    @property
    def entry_id(self) -> str:
        return self._entry_id


class LightSwitch(RestoreEntity, SwitchEntity):
    entity_description = _LIGHT_DESCRIPTION
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        *,
        hass: HomeAssistant,
        entry: AdaptiveLightingConfigEntry,
        subentry_id: str,
        light_entity_id: str,
    ) -> None:
        self._hass = hass
        self._controller = entry.runtime_data
        self._subentry_id = subentry_id
        self._light_entity_id = light_entity_id
        self._attr_unique_id = f"{subentry_id}_light"

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        enabled = last.state != "off" if last is not None else True
        lights = _enabled_states(self._hass, _LIGHT_ENABLED_KEY)
        lights[self._subentry_id] = enabled
        self.async_on_remove(self._controller.dispatcher.subscribe(IntensityChanged, self._on_intensity_changed))
        self.async_write_ha_state()
        self.async_on_remove(bind_to_light_device(self._hass, self.entity_id, self._light_entity_id))

    def _on_intensity_changed(self, event: IntensityChanged) -> None:
        if event.entity_id == self._light_entity_id:
            self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, int]:
        light = self._controller.get_light(self._light_entity_id)
        return {"intensity": light.intensity} if light is not None else {}

    @property
    def is_on(self) -> bool:
        return is_light_enabled(self._hass, self._subentry_id)

    async def async_turn_on(self, **kwargs: object) -> None:
        lights = _enabled_states(self._hass, _LIGHT_ENABLED_KEY)
        lights[self._subentry_id] = True
        self.async_write_ha_state()
        self._controller.dispatcher.dispatch(ControllerEnabledChanged())

    async def async_turn_off(self, **kwargs: object) -> None:
        lights = _enabled_states(self._hass, _LIGHT_ENABLED_KEY)
        lights[self._subentry_id] = False
        self.async_write_ha_state()
        self._controller.dispatcher.dispatch(ControllerEnabledChanged())


class SleepModeSwitch(SwitchEntity):
    entity_description = _SLEEP_MODE_DESCRIPTION
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: AdaptiveLightingConfigEntry) -> None:
        self._hass = hass
        self._controller = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_sleep_mode"
        self._attr_device_info = controller_device_info(entry.entry_id, entry.title)

    async def async_added_to_hass(self) -> None:
        unsub = self._controller.dispatcher.subscribe(SleepModeChanged, self._on_sleep_mode_changed)
        self.async_on_remove(unsub)

    def _on_sleep_mode_changed(self, _event: SleepModeChanged) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return any(
            light.sleep_mode
            for light in (self._controller.get_light(eid) for eid in self._controller.managed_entity_ids)
            if light is not None
        )

    async def async_turn_on(self, **kwargs: object) -> None:
        for entity_id in self._controller.managed_entity_ids:
            await self._controller.set_sleep_mode(entity_id, True)

    async def async_turn_off(self, **kwargs: object) -> None:
        for entity_id in self._controller.managed_entity_ids:
            await self._controller.set_sleep_mode(entity_id, False)
