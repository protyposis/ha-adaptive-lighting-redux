"""Verify that upgrading from main preserves per-light entity registry entries."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import orjson
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adaptive_lighting_redux import async_migrate_entry
from custom_components.adaptive_lighting_redux.const import (
    CONF_CONTROLLER_NAME,
    CONF_LIGHT_ENTITY_ID,
    DOMAIN,
    SUBENTRY_TYPE_CONTROLLER,
    SUBENTRY_TYPE_LIGHT,
)
from custom_components.adaptive_lighting_redux.migrations._types import Migration


@pytest.mark.parametrize("load_registries", [False])
@pytest.mark.parametrize("case", ["matching_light", "controller_subentry", "missing_light", "different_device"])
async def test_m001_removes_only_matching_split_device(
    hass: HomeAssistant, hass_storage: dict[str, object], case: str
) -> None:
    light_owner = MockConfigEntry(domain="mqtt")
    light_owner.add_to_hass(hass)
    controller = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_CONTROLLER_NAME: "Living Room"},
        version=1,
        minor_version=2,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_CONTROLLER if case == "controller_subentry" else SUBENTRY_TYPE_LIGHT,
                "title": "Living Room Light",
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: "light.living_room"},
            },
        ],
    )
    controller.add_to_hass(hass)
    subentry_id = next(iter(controller.subentries))

    identifier = ("mqtt", "living-room-bulb")
    shared = dr.DeviceEntry(config_entry_id=light_owner.entry_id)
    hass_storage["core.device_registry"] = {
        "version": 1,
        "minor_version": 12,
        "data": {
            "devices": [
                orjson.loads(orjson.dumps(shared.as_storage_fragment))
                | {
                    "identifiers": [list(identifier)],
                    "config_entries": [light_owner.entry_id, controller.entry_id],
                    "config_entries_subentries": {
                        light_owner.entry_id: [None],
                        controller.entry_id: [subentry_id],
                    },
                }
            ],
            "deleted_devices": [],
        },
    }
    dr.async_setup(hass)
    await ar.async_load(hass)
    with patch.object(dr, "CLEANUP_DELAY", 0):
        await dr.async_load(hass)
    await er.async_load(hass)
    await ir.async_load(hass)

    devices = dr.async_get(hass)
    original = devices.async_get_device_by_identifier(identifier, light_owner.entry_id)
    duplicate = devices.async_get_device_by_identifier(identifier, controller.entry_id)
    assert original is not None
    assert duplicate is not None
    entities = er.async_get(hass)
    if case != "matching_light":
        if case == "different_device":
            replacement = devices.async_get_or_create(
                config_entry_id=light_owner.entry_id, identifiers={("mqtt", "replacement-bulb")}
            )
            light = entities.async_get_or_create(
                "light",
                "mqtt",
                "replacement-bulb",
                suggested_object_id="living_room",
                config_entry=light_owner,
                device_id=replacement.id,
            )
            assert light.entity_id == "light.living_room"
        assert await async_migrate_entry(hass, controller)
        assert controller.minor_version == 3
        assert devices.async_get(duplicate.id) is not None
        return

    light = entities.async_get_or_create(
        "light",
        "mqtt",
        "living-room-bulb",
        suggested_object_id="living_room",
        config_entry=light_owner,
        device_id=original.id,
    )
    assert light.entity_id == "light.living_room"
    switch = entities.async_get_or_create(
        "switch",
        DOMAIN,
        f"{subentry_id}_light",
        config_entry=controller,
        config_subentry_id=subentry_id,
        device_id=duplicate.id,
    )
    switch = entities.async_update_entity(switch.entity_id, name="My adaptive switch")
    disabled_status = entities.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{subentry_id}_al_status",
        config_entry=controller,
        config_subentry_id=subentry_id,
        device_id=duplicate.id,
        disabled_by=er.RegistryEntryDisabler.USER,
    )

    assert await hass.config_entries.async_setup(controller.entry_id)
    await hass.async_block_till_done()

    assert controller.minor_version == 3
    assert controller.state is ConfigEntryState.LOADED
    assert devices.async_get(duplicate.id) is None
    assert devices.async_get(original.id) is not None
    assert entities.async_get(light.entity_id) == light
    migrated_switch = entities.async_get(switch.entity_id)
    assert migrated_switch is not None
    assert migrated_switch.device_id == original.id
    assert migrated_switch.unique_id == switch.unique_id
    assert migrated_switch.name == "My adaptive switch"
    migrated_status = entities.async_get(disabled_status.entity_id)
    assert migrated_status is not None
    assert migrated_status.disabled_by == er.RegistryEntryDisabler.USER


async def test_failed_migration_can_retry_without_advancing_entry_version(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, version=1, minor_version=2)
    entry.add_to_hass(hass)
    migrate = AsyncMock(side_effect=[False, True])
    with patch(
        "custom_components.adaptive_lighting_redux.migrations._MIGRATIONS",
        (Migration(3, "Test retry", migrate),),
    ):
        assert not await async_migrate_entry(hass, entry)
        assert entry.minor_version == 2
        assert await async_migrate_entry(hass, entry)
        assert entry.minor_version == 3
        assert await async_migrate_entry(hass, entry)
    assert migrate.await_count == 2
