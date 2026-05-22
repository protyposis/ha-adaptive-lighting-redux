"""Integration test for entry migration m001 (unique_id prefix unification)."""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.adaptive_lighting_redux.const import (
    CONF_CONTROLLER_NAME,
    DOMAIN,
)


@pytest.mark.asyncio
async def test_m001_rewrites_legacy_switch_unique_ids(hass: HomeAssistant) -> None:
    """Pre-migration unique_ids alx_controller_<title> / alx_sleep_mode_<title>
    are rewritten to <entry_id>_controller / <entry_id>_sleep_mode and the
    entry's minor_version is bumped to 1."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Living Room",
        data={CONF_CONTROLLER_NAME: "Living Room"},
        options={},
        version=1,
        minor_version=0,
    )
    entry.add_to_hass(hass)

    registry = er.async_get(hass)
    legacy_controller = registry.async_get_or_create("switch", DOMAIN, "alx_controller_Living Room", config_entry=entry)
    legacy_sleep = registry.async_get_or_create("switch", DOMAIN, "alx_sleep_mode_Living Room", config_entry=entry)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.minor_version == 1
    assert entry.state is ConfigEntryState.LOADED

    updated_controller = registry.async_get(legacy_controller.entity_id)
    updated_sleep = registry.async_get(legacy_sleep.entity_id)
    assert updated_controller is not None
    assert updated_sleep is not None
    assert updated_controller.unique_id == f"{entry.entry_id}_controller"
    assert updated_sleep.unique_id == f"{entry.entry_id}_sleep_mode"


@pytest.mark.asyncio
async def test_m001_is_idempotent_when_no_legacy_entities(hass: HomeAssistant) -> None:
    """Fresh install (no legacy unique_ids) still bumps minor_version cleanly."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bedroom",
        data={CONF_CONTROLLER_NAME: "Bedroom"},
        options={},
        version=1,
        minor_version=0,
    )
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.minor_version == 1
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.asyncio
async def test_m001_skipped_when_already_migrated(hass: HomeAssistant) -> None:
    """Entry already at minor_version=1 is not re-migrated."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Kitchen",
        data={CONF_CONTROLLER_NAME: "Kitchen"},
        options={},
        version=1,
        minor_version=1,
    )
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.minor_version == 1
    assert entry.state is ConfigEntryState.LOADED
