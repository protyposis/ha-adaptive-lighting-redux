"""Adaptive Lighting Redux integration setup."""
# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportAny=false, reportExplicitAny=false, reportUnusedParameter=false
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_LIGHT_ENTITY_ID, SUBENTRY_TYPE_LIGHT

if TYPE_CHECKING:
    pass

_LOGGER = logging.getLogger(__name__)

type AdaptiveLightingConfigEntry = ConfigEntry  # typed alias, coordinator set later


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Adaptive Lighting Redux from a config entry."""
    # Coordinator is imported here to avoid circular imports
    from .coordinator import AdaptiveLightingCoordinator  # noqa: PLC0415

    coordinator = AdaptiveLightingCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.async_setup()
    entry.async_on_unload(entry.add_update_listener(async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    coordinator = entry.runtime_data
    await coordinator.async_unload()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clean up runtime data when the config entry is removed."""
    if hasattr(entry, "runtime_data"):
        await entry.runtime_data.async_unload()


async def async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Sync runtime-managed lights when config entry data changes."""
    coordinator = entry.runtime_data
    await _async_sync_light_subentries(coordinator, entry)


async def _async_sync_light_subentries(coordinator: Any, entry: ConfigEntry) -> None:
    """Diff current subentries against coordinator-managed lights."""
    current_subentries: dict[str, Any] = {}
    for subentry in entry.subentries.values():
        if getattr(subentry, "subentry_type", None) != SUBENTRY_TYPE_LIGHT:
            continue
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
        if entity_id:
            current_subentries[entity_id] = subentry

    managed_entity_ids = set(coordinator.managed_entity_ids)
    current_entity_ids = set(current_subentries)

    for entity_id in managed_entity_ids - current_entity_ids:
        await coordinator.async_remove_light(entity_id)

    for entity_id in current_entity_ids - managed_entity_ids:
        await coordinator.async_add_light(current_subentries[entity_id])
