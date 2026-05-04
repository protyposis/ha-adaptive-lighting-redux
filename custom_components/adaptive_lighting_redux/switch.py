# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import slugify

from .const import CONF_LIGHT_ENTITY_ID, DOMAIN, SUBENTRY_TYPE_CONTROLLER, SUBENTRY_TYPE_LIGHT
from .device_helpers import bind_to_light_device, controller_device_info
from .dispatcher import SleepModeChanged

if TYPE_CHECKING:
    from .coordinator import AdaptiveLightingCoordinator

_LOGGER = logging.getLogger(__name__)

_CONTROLLER_ENABLED_KEY = "controller_enabled"
_LIGHT_ENABLED_KEY = "light_enabled"

_CONTROLLER_DESCRIPTION = SwitchEntityDescription(
    key="al_controller",
    translation_key="al_controller",
    entity_category=EntityCategory.CONFIG,
    icon="mdi:theme-light-dark",
)

_LIGHT_DESCRIPTION = SwitchEntityDescription(
    key="al_light",
    translation_key="al_light",
    entity_category=EntityCategory.CONFIG,
    icon="mdi:theme-light-dark",
)

_SLEEP_MODE_DESCRIPTION = SwitchEntityDescription(
    key="al_sleep_mode",
    translation_key="al_sleep_mode",
    entity_category=EntityCategory.CONFIG,
    icon="mdi:sleep",
)


def _domain_data(hass: HomeAssistant) -> dict[str, Any]:
    if DOMAIN not in hass.data:
        hass.data[DOMAIN] = {}
    return hass.data[DOMAIN]  # type: ignore[return-value]


def is_controller_enabled(hass: HomeAssistant, entry_id: str) -> bool:
    controllers: dict[str, bool] = _domain_data(hass).get(_CONTROLLER_ENABLED_KEY, {})
    return controllers.get(entry_id, True)


def is_light_enabled(hass: HomeAssistant, subentry_id: str) -> bool:
    lights: dict[str, bool] = _domain_data(hass).get(_LIGHT_ENABLED_KEY, {})
    return lights.get(subentry_id, True)


def is_adaptation_enabled(hass: HomeAssistant, entry_id: str, subentry_id: str) -> bool:
    return is_controller_enabled(hass, entry_id) and is_light_enabled(hass, subentry_id)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator: AdaptiveLightingCoordinator = entry.runtime_data

    def _add_for_subentry(subentry: ConfigSubentry) -> None:
        light_entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        if light_entity_id:
            async_add_entities(
                [
                    ALLightSwitch(
                        hass=hass, entry=entry, subentry_id=subentry.subentry_id, light_entity_id=light_entity_id
                    )
                ],
                config_subentry_id=subentry.subentry_id,
            )

    coordinator.register_new_subentry_handler(_add_for_subentry)

    controller_subentry = next(
        (s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_CONTROLLER), None
    )
    controller_subentry_id = controller_subentry.subentry_id if controller_subentry else None
    async_add_entities(
        [ALControllerSwitch(hass, entry), ALSleepModeSwitch(hass, entry)],
        config_subentry_id=controller_subentry_id,
    )

    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            continue
        light_entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        if light_entity_id:
            async_add_entities(
                [
                    ALLightSwitch(
                        hass=hass,
                        entry=entry,
                        subentry_id=subentry.subentry_id,
                        light_entity_id=light_entity_id,
                    )
                ],
                config_subentry_id=subentry.subentry_id,
            )


class ALControllerSwitch(RestoreEntity, SwitchEntity):
    entity_description = _CONTROLLER_DESCRIPTION
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._coordinator: AdaptiveLightingCoordinator = entry.runtime_data
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"alx_controller_{entry.title}"
        self.entity_id = f"switch.alx_{slugify(entry.title)}"
        self._attr_device_info = controller_device_info(entry.entry_id, entry.title)

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        enabled = last.state != "off" if last is not None else True
        controllers: dict[str, bool] = _domain_data(self._hass).setdefault(_CONTROLLER_ENABLED_KEY, {})
        controllers[self._entry_id] = enabled
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return is_controller_enabled(self._hass, self._entry_id)

    async def async_turn_on(self, **kwargs: Any) -> None:
        controllers: dict[str, bool] = _domain_data(self._hass).setdefault(_CONTROLLER_ENABLED_KEY, {})
        controllers[self._entry_id] = True
        self.async_write_ha_state()
        self._coordinator.notify_status_listeners()

    async def async_turn_off(self, **kwargs: Any) -> None:
        controllers: dict[str, bool] = _domain_data(self._hass).setdefault(_CONTROLLER_ENABLED_KEY, {})
        controllers[self._entry_id] = False
        self.async_write_ha_state()
        self._coordinator.notify_status_listeners()


class ALLightSwitch(RestoreEntity, SwitchEntity):
    entity_description = _LIGHT_DESCRIPTION
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        *,
        hass: HomeAssistant,
        entry: ConfigEntry,
        subentry_id: str,
        light_entity_id: str,
    ) -> None:
        self._hass = hass
        self._coordinator: AdaptiveLightingCoordinator = entry.runtime_data
        self._subentry_id = subentry_id
        self._light_entity_id = light_entity_id
        light_name = slugify(light_entity_id.removeprefix("light."))
        self._attr_unique_id = f"{subentry_id}_light"
        self.entity_id = f"switch.alx_{light_name}"

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        enabled = last.state != "off" if last is not None else True
        lights: dict[str, bool] = _domain_data(self._hass).setdefault(_LIGHT_ENABLED_KEY, {})
        lights[self._subentry_id] = enabled
        self.async_write_ha_state()
        bind_to_light_device(self._hass, self.entity_id, self._light_entity_id)

    @property
    def is_on(self) -> bool:
        return is_light_enabled(self._hass, self._subentry_id)

    async def async_turn_on(self, **kwargs: Any) -> None:
        lights: dict[str, bool] = _domain_data(self._hass).setdefault(_LIGHT_ENABLED_KEY, {})
        lights[self._subentry_id] = True
        self.async_write_ha_state()
        self._coordinator.notify_status_listeners()

    async def async_turn_off(self, **kwargs: Any) -> None:
        lights: dict[str, bool] = _domain_data(self._hass).setdefault(_LIGHT_ENABLED_KEY, {})
        lights[self._subentry_id] = False
        self.async_write_ha_state()
        self._coordinator.notify_status_listeners()


class ALSleepModeSwitch(SwitchEntity):
    entity_description = _SLEEP_MODE_DESCRIPTION
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._coordinator: AdaptiveLightingCoordinator = entry.runtime_data
        self._attr_unique_id = f"alx_sleep_mode_{entry.title}"
        self.entity_id = f"switch.alx_{slugify(entry.title)}_sleep_mode"
        self._attr_device_info = controller_device_info(entry.entry_id, entry.title)

    async def async_added_to_hass(self) -> None:
        unsub = self._coordinator.dispatcher.subscribe(SleepModeChanged, self._on_sleep_mode_changed)
        self.async_on_remove(unsub)

    def _on_sleep_mode_changed(self, _event: SleepModeChanged) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return any(
            light.sleep_mode
            for light in (self._coordinator.get_light(eid) for eid in self._coordinator.managed_entity_ids)
            if light is not None
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        for entity_id in self._coordinator.managed_entity_ids:
            await self._coordinator.set_sleep_mode(entity_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        for entity_id in self._coordinator.managed_entity_ids:
            await self._coordinator.set_sleep_mode(entity_id, False)
