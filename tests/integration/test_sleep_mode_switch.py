# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingParameterType=false, reportMissingTypeArgument=false, reportAttributeAccessIssue=false, reportUntypedFunctionDecorator=false, reportAssignmentType=false
from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.adaptive_lighting_redux.const import (
    CONF_CONTROLLER_NAME,
    CONF_LIGHT_ENTITY_ID,
    DOMAIN,
    SUBENTRY_TYPE_CONTROLLER,
    SUBENTRY_TYPE_LIGHT,
)

from .test_setup import CONTROLLER_OPTIONS


@pytest.fixture
def controller_entry_with_two_lights(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Sleep Test Controller",
        data={CONF_CONTROLLER_NAME: "Sleep Test Controller"},
        options=CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_CONTROLLER,
                "title": "Controller",
                "data": {},
                "unique_id": None,
            },
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Light A",
                "data": {CONF_LIGHT_ENTITY_ID: "light.sleep_a"},
                "unique_id": None,
            },
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Light B",
                "data": {CONF_LIGHT_ENTITY_ID: "light.sleep_b"},
                "unique_id": None,
            },
        ],
    )
    entry.add_to_hass(hass)
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    with patch("homeassistant.helpers.sun.get_astral_location"):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return f"switch.alx_{entry.title.lower().replace(' ', '_')}_sleep_mode"


async def test_sleep_mode_switch_is_created_for_controller(
    hass: HomeAssistant, controller_entry_with_two_lights: MockConfigEntry
) -> None:
    sleep_eid = await _setup(hass, controller_entry_with_two_lights)
    state = hass.states.get(sleep_eid)
    assert state is not None, f"sleep-mode switch entity {sleep_eid} should be registered"
    assert state.state == STATE_OFF


async def test_sleep_mode_switch_turn_on_enables_all_managed_lights(
    hass: HomeAssistant, controller_entry_with_two_lights: MockConfigEntry
) -> None:
    sleep_eid = await _setup(hass, controller_entry_with_two_lights)

    await hass.services.async_call("switch", "turn_on", {"entity_id": sleep_eid}, blocking=True)
    await hass.async_block_till_done()

    coordinator = hass.data[DOMAIN]["coordinators"][controller_entry_with_two_lights.entry_id]
    light_a = coordinator.get_light("light.sleep_a")
    light_b = coordinator.get_light("light.sleep_b")
    assert light_a is not None and light_a.sleep_mode is True
    assert light_b is not None and light_b.sleep_mode is True
    sleep_state = hass.states.get(sleep_eid)
    assert sleep_state is not None and sleep_state.state == STATE_ON


async def test_sleep_mode_switch_turn_off_clears_all_managed_lights(
    hass: HomeAssistant, controller_entry_with_two_lights: MockConfigEntry
) -> None:
    sleep_eid = await _setup(hass, controller_entry_with_two_lights)
    coordinator = hass.data[DOMAIN]["coordinators"][controller_entry_with_two_lights.entry_id]

    await coordinator.set_sleep_mode("light.sleep_a", True)
    await coordinator.set_sleep_mode("light.sleep_b", True)
    await hass.async_block_till_done()
    on_state = hass.states.get(sleep_eid)
    assert on_state is not None and on_state.state == STATE_ON

    await hass.services.async_call("switch", "turn_off", {"entity_id": sleep_eid}, blocking=True)
    await hass.async_block_till_done()

    light_a = coordinator.get_light("light.sleep_a")
    light_b = coordinator.get_light("light.sleep_b")
    assert light_a is not None and light_a.sleep_mode is False
    assert light_b is not None and light_b.sleep_mode is False
    off_state = hass.states.get(sleep_eid)
    assert off_state is not None and off_state.state == STATE_OFF
