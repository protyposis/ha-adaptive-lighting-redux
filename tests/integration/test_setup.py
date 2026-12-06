from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adaptive_lighting_redux import async_setup
from custom_components.adaptive_lighting_redux.config_flow import CONTROLLER_SUBENTRY_TITLE
from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_CONTROLLER_NAME,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_LIGHTS,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
    DEFAULT_OFFSET_MINUTES,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_TRANSITION,
    DOMAIN,
    ENTRY_TYPE_SIMULATED,
    SUBENTRY_TYPE_CONTROLLER,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
)
from custom_components.adaptive_lighting_redux.controller import Controller
from custom_components.adaptive_lighting_redux.simulated_light import CONF_SIMULATED_DEVICES, CONF_SIMULATED_LIGHTS

CONTROLLER_OPTIONS = {
    CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
    CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
    CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
    CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
    CONF_TRANSITION: DEFAULT_TRANSITION,
    CONF_INTERVAL: DEFAULT_INTERVAL,
    CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
}


@pytest.fixture
def controller_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Controller",
        data={CONF_CONTROLLER_NAME: "Test Controller"},
        options=CONTROLLER_OPTIONS,
    )
    entry.add_to_hass(hass)
    return entry


async def test_entry_loads_successfully(hass: HomeAssistant, controller_entry: MockConfigEntry) -> None:
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(controller_entry.entry_id)
        await hass.async_block_till_done()

    assert controller_entry.state == ConfigEntryState.LOADED


async def test_entry_unloads_successfully(hass: HomeAssistant, controller_entry: MockConfigEntry) -> None:
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(controller_entry.entry_id)
        await hass.async_block_till_done()

    assert await hass.config_entries.async_unload(controller_entry.entry_id)
    assert controller_entry.state == ConfigEntryState.NOT_LOADED


async def test_domain_data_registered(hass: HomeAssistant, controller_entry: MockConfigEntry) -> None:
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(controller_entry.entry_id)
        await hass.async_block_till_done()

    assert DOMAIN in hass.data
    assert "controllers" in hass.data[DOMAIN]
    assert controller_entry.entry_id in hass.data[DOMAIN]["controllers"]


async def test_failed_platform_unload_keeps_controller_registered(
    hass: HomeAssistant, controller_entry: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_setup(controller_entry.entry_id)

    with patch.object(hass.config_entries, "async_unload_platforms", return_value=False):
        assert not await hass.config_entries.async_unload(controller_entry.entry_id)

    assert controller_entry.state is ConfigEntryState.FAILED_UNLOAD
    assert controller_entry.entry_id in hass.data[DOMAIN]["controllers"]


async def test_failed_setup_releases_global_interceptors(
    hass: HomeAssistant, controller_entry: MockConfigEntry
) -> None:
    with patch.object(Controller, "async_setup", side_effect=RuntimeError("controller setup failed")):
        assert not await hass.config_entries.async_setup(controller_entry.entry_id)

    assert controller_entry.state is ConfigEntryState.SETUP_ERROR
    assert hass.data[DOMAIN]["interceptor_refcount"] == 0
    assert hass.data[DOMAIN]["service_call_dispatcher_refcount"] == 0


@pytest.fixture
def controller_entry_with_light(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Controller",
        data={CONF_CONTROLLER_NAME: "Test Controller"},
        options=CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_CONTROLLER,
                "title": CONTROLLER_SUBENTRY_TITLE,
                "data": {},
                "unique_id": None,
            },
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Test Light",
                "data": {CONF_LIGHT_ENTITY_ID: "light.test"},
                "unique_id": None,
            },
        ],
    )
    entry.add_to_hass(hass)
    return entry


async def test_subentry_structure(hass: HomeAssistant, controller_entry_with_light: MockConfigEntry) -> None:
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(controller_entry_with_light.entry_id)
        await hass.async_block_till_done()

    subentries = list(controller_entry_with_light.subentries.values())
    types = [s.subentry_type for s in subentries]

    assert SUBENTRY_TYPE_CONTROLLER in types
    assert SUBENTRY_TYPE_LIGHT in types

    controller_subentry = next(s for s in subentries if s.subentry_type == SUBENTRY_TYPE_CONTROLLER)
    assert controller_subentry.title == CONTROLLER_SUBENTRY_TITLE
    assert subentries[0].subentry_type == SUBENTRY_TYPE_CONTROLLER


async def test_deferred_light_callbacks_do_not_run_after_unload(
    hass: HomeAssistant, controller_entry_with_light: MockConfigEntry
) -> None:
    entry = controller_entry_with_light
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)

    with (
        patch("custom_components.adaptive_lighting_redux._friendly_title") as title,
        patch("custom_components.adaptive_lighting_redux.device_helpers._try_bind") as bind,
    ):
        hass.states.async_set("light.test", "off", {"friendly_name": "Late light"})
        await hass.async_block_till_done()
    title.assert_not_called()
    bind.assert_not_called()


async def test_yaml_setup_reconciles_light_subentries(
    hass: HomeAssistant, controller_entry_with_light: MockConfigEntry
) -> None:
    entry = controller_entry_with_light
    group = er.async_get(hass).async_get_or_create("light", "group", "kitchen")
    hass.config_entries.async_update_entry(
        entry,
        data={
            **entry.data,
            CONF_LIGHTS: [{CONF_LIGHT_ENTITY_ID: "light.new"}, {CONF_LIGHT_ENTITY_ID: group.entity_id}],
        },
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert {
        subentry.data[CONF_LIGHT_ENTITY_ID]
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_LIGHT
    } == {"light.new"}
    assert entry.runtime_data.managed_entity_ids == ["light.new"]


async def test_yaml_reimport_updates_existing_controller(hass: HomeAssistant) -> None:
    config = {CONF_CONTROLLER_NAME: "Kitchen", CONF_MIN_BRIGHTNESS: 20, CONF_LIGHTS: []}
    await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data=config)
    await hass.async_block_till_done()
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert entry.state is ConfigEntryState.LOADED

    lights = [{CONF_LIGHT_ENTITY_ID: "light.kitchen"}]
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_IMPORT}, data={**config, CONF_MIN_BRIGHTNESS: 40, CONF_LIGHTS: lights}
    )
    await hass.async_block_till_done()

    assert result.get("type") is FlowResultType.ABORT
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
    assert entry.options[CONF_MIN_BRIGHTNESS] == 40
    assert entry.runtime_data.managed_entity_ids == ["light.kitchen"]

    await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data=config)
    await hass.async_block_till_done()

    assert entry.runtime_data.managed_entity_ids == []


async def test_controller_keeps_light_device_with_original_owner(
    hass: HomeAssistant, controller_entry_with_light: MockConfigEntry
) -> None:
    """Adding a light subentry leaves ownership with the light's integration."""
    fake_light_entry = MockConfigEntry(domain="fake", title="Fake Lights")
    fake_light_entry.add_to_hass(hass)

    device_reg = dr.async_get(hass)
    entity_reg = er.async_get(hass)

    fake_device = device_reg.async_get_or_create(
        config_entry_id=fake_light_entry.entry_id,
        identifiers={("fake", "fake_light")},
        name="Test Light",
    )
    entity_reg.async_get_or_create(
        "light",
        "fake",
        "test",
        suggested_object_id="test",
        config_entry=fake_light_entry,
        device_id=fake_device.id,
    )

    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(controller_entry_with_light.entry_id)
        await hass.async_block_till_done()

    light_device = device_reg.async_get(fake_device.id)
    assert light_device is not None
    assert light_device.config_entry_id == fake_light_entry.entry_id
    assert light_device.config_subentry_id is None


async def test_removing_one_controller_does_not_delete_other_controller_devices(
    hass: HomeAssistant,
) -> None:
    entry_a = MockConfigEntry(
        domain=DOMAIN,
        title="Controller A",
        data={CONF_CONTROLLER_NAME: "Controller A"},
        options=CONTROLLER_OPTIONS,
    )
    entry_b = MockConfigEntry(
        domain=DOMAIN,
        title="Controller B",
        data={CONF_CONTROLLER_NAME: "Controller B"},
        options=CONTROLLER_OPTIONS,
    )
    entry_a.add_to_hass(hass)
    entry_b.add_to_hass(hass)

    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(entry_a.entry_id)
        await hass.async_block_till_done()

    device_reg = dr.async_get(hass)

    device_a = device_reg.async_get_device_by_identifier((DOMAIN, entry_a.entry_id), entry_a.entry_id)
    device_b = device_reg.async_get_device_by_identifier((DOMAIN, entry_b.entry_id), entry_b.entry_id)
    assert device_a is not None, "Controller A device should exist after setup"
    assert device_b is not None, "Controller B device should exist after setup"

    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_remove(entry_a.entry_id)
        await hass.async_block_till_done()

    device_b_after = device_reg.async_get(device_b.id)
    assert device_b_after is not None, "Controller B device must not be deleted when Controller A is removed"


_DEVICE_A = {"name": "Sim A", "unique_id": "sim_a", "color_modes": ["brightness"]}
_DEVICE_B = {"name": "Sim B", "unique_id": "sim_b", "color_modes": ["brightness"]}


async def test_simulated_devices_resync_updates_existing_entry(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Simulated Lights",
        data={"entry_type": ENTRY_TYPE_SIMULATED, CONF_SIMULATED_DEVICES: [_DEVICE_A]},
    )
    entry.add_to_hass(hass)

    yaml_config = {
        DOMAIN: {"development": {CONF_SIMULATED_LIGHTS: True, CONF_SIMULATED_DEVICES: [_DEVICE_A, _DEVICE_B]}}
    }
    assert await async_setup(hass, yaml_config)
    await hass.async_block_till_done()

    assert entry.data[CONF_SIMULATED_DEVICES] == [_DEVICE_A, _DEVICE_B]


async def test_simulated_devices_resync_noop_when_unchanged(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Simulated Lights",
        data={"entry_type": ENTRY_TYPE_SIMULATED, CONF_SIMULATED_DEVICES: [_DEVICE_A]},
    )
    entry.add_to_hass(hass)
    original_modified = entry.modified_at

    yaml_config = {DOMAIN: {"development": {CONF_SIMULATED_LIGHTS: True, CONF_SIMULATED_DEVICES: [_DEVICE_A]}}}
    assert await async_setup(hass, yaml_config)
    await hass.async_block_till_done()

    assert entry.modified_at == original_modified
    assert entry.data[CONF_SIMULATED_DEVICES] == [_DEVICE_A]


async def test_simulated_devices_resync_drops_key_when_yaml_omits_it(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Simulated Lights",
        data={"entry_type": ENTRY_TYPE_SIMULATED, CONF_SIMULATED_DEVICES: [_DEVICE_A]},
    )
    entry.add_to_hass(hass)

    yaml_config = {DOMAIN: {"development": {CONF_SIMULATED_LIGHTS: True}}}
    assert await async_setup(hass, yaml_config)
    await hass.async_block_till_done()

    assert CONF_SIMULATED_DEVICES not in entry.data
    assert entry.data["entry_type"] == ENTRY_TYPE_SIMULATED
