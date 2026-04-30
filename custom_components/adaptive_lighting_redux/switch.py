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

from .const import CONF_LIGHT_ENTITY_ID, DOMAIN, SUBENTRY_TYPE_LIGHT, SUBENTRY_TYPE_PROFILE
from .device_helpers import bind_to_light_device, profile_device_info

if TYPE_CHECKING:
    from .coordinator import AdaptiveLightingCoordinator

_LOGGER = logging.getLogger(__name__)

_PROFILE_ENABLED_KEY = "profile_enabled"
_LIGHT_ENABLED_KEY = "light_enabled"

_PROFILE_DESCRIPTION = SwitchEntityDescription(
    key="al_profile",
    translation_key="al_profile",
    entity_category=EntityCategory.CONFIG,
    icon="mdi:theme-light-dark",
)

_LIGHT_DESCRIPTION = SwitchEntityDescription(
    key="al_light",
    translation_key="al_light",
    entity_category=EntityCategory.CONFIG,
    icon="mdi:theme-light-dark",
)


def _domain_data(hass: HomeAssistant) -> dict[str, Any]:
    if DOMAIN not in hass.data:
        hass.data[DOMAIN] = {}
    return hass.data[DOMAIN]  # type: ignore[return-value]


def is_profile_enabled(hass: HomeAssistant, entry_id: str) -> bool:
    profiles: dict[str, bool] = _domain_data(hass).get(_PROFILE_ENABLED_KEY, {})
    return profiles.get(entry_id, True)


def is_light_enabled(hass: HomeAssistant, subentry_id: str) -> bool:
    lights: dict[str, bool] = _domain_data(hass).get(_LIGHT_ENABLED_KEY, {})
    return lights.get(subentry_id, True)


def is_adaptation_enabled(hass: HomeAssistant, entry_id: str, subentry_id: str) -> bool:
    return is_profile_enabled(hass, entry_id) and is_light_enabled(hass, subentry_id)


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

    profile_subentry = next((s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_PROFILE), None)
    profile_subentry_id = profile_subentry.subentry_id if profile_subentry else None
    async_add_entities([ALProfileSwitch(hass, entry)], config_subentry_id=profile_subentry_id)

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


class ALProfileSwitch(RestoreEntity, SwitchEntity):
    entity_description = _PROFILE_DESCRIPTION
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._coordinator: AdaptiveLightingCoordinator = entry.runtime_data
        self._entry_id = entry.entry_id
        self._attr_unique_id = f"alx_profile_{entry.title}"
        self.entity_id = f"switch.alx_{slugify(entry.title)}"
        self._attr_device_info = profile_device_info(entry.entry_id, entry.title)

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_state()
        enabled = last.state != "off" if last is not None else True
        profiles: dict[str, bool] = _domain_data(self._hass).setdefault(_PROFILE_ENABLED_KEY, {})
        profiles[self._entry_id] = enabled
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return is_profile_enabled(self._hass, self._entry_id)

    async def async_turn_on(self, **kwargs: Any) -> None:
        profiles: dict[str, bool] = _domain_data(self._hass).setdefault(_PROFILE_ENABLED_KEY, {})
        profiles[self._entry_id] = True
        self.async_write_ha_state()
        self._coordinator.notify_status_listeners()

    async def async_turn_off(self, **kwargs: Any) -> None:
        profiles: dict[str, bool] = _domain_data(self._hass).setdefault(_PROFILE_ENABLED_KEY, {})
        profiles[self._entry_id] = False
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
