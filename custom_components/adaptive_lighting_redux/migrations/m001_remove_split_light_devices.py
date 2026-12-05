"""Rejoin per-light entities with their light after Core splits shared devices."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from ..const import CONF_LIGHT_ENTITY_ID, SUBENTRY_TYPE_LIGHT
from ._types import Migration

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


async def _run(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    for duplicate in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if duplicate.composite_device_id is None or duplicate.config_subentry_id is None:
            continue
        subentry = entry.subentries.get(duplicate.config_subentry_id)
        if subentry is None or subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            continue
        light = entities.async_get(subentry.data.get(CONF_LIGHT_ENTITY_ID, ""))
        if light is None or light.device_id is None:
            continue
        original = devices.async_get(light.device_id, include_composite_devices=False)
        if (
            not isinstance(original, dr.DeviceEntry)
            or original.config_entry_id == entry.entry_id
            or original.composite_device_id != duplicate.composite_device_id
        ):
            continue

        # Core removes entities still owned by the deleted device's subentry.
        for entity in er.async_entries_for_device(entities, duplicate.id, include_disabled_entities=True):
            if entity.config_entry_id == entry.entry_id:
                entities.async_update_entity(entity.entity_id, device_id=original.id)
        devices.async_remove_device(duplicate.id)
    return True


MIGRATION = Migration(
    # Existing installs on main already have minor version 2.
    target_minor_version=3,
    description="Remove duplicate light devices created by Core's registry upgrade",
    run=_run,
)
