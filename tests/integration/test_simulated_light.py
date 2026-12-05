"""Verify that YAML-configured simulated lights restore state and unload."""

from __future__ import annotations

import pytest
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
    ColorMode,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import mock_restore_cache

from custom_components.adaptive_lighting_redux.const import DOMAIN
from custom_components.adaptive_lighting_redux.simulated_light import CONF_SIMULATED_DEVICES, CONF_SIMULATED_LIGHTS


@pytest.mark.parametrize(
    ("mode", "attribute", "restored", "updated"),
    [
        (ColorMode.COLOR_TEMP, ATTR_COLOR_TEMP_KELVIN, 4000, 4200),
        (ColorMode.HS, ATTR_HS_COLOR, (30.0, 60.0), (40.0, 70.0)),
        (ColorMode.RGBW, ATTR_RGBW_COLOR, (60, 70, 80, 90), (50, 60, 70, 80)),
        (ColorMode.RGBWW, ATTR_RGBWW_COLOR, (60, 70, 80, 90, 100), (50, 60, 70, 80, 90)),
    ],
)
async def test_yaml_simulated_light_restores_changes_and_unloads(
    hass: HomeAssistant,
    mode: ColorMode,
    attribute: str,
    restored: int | tuple[float, ...],
    updated: int | tuple[float, ...],
) -> None:
    entity_id = "light.simulated_test"
    mock_restore_cache(hass, [State(entity_id, STATE_ON, {ATTR_BRIGHTNESS: 120, attribute: restored})])
    device = {"name": "Simulated Test", "unique_id": "simulated_test", "color_modes": [mode.value]}
    config = {DOMAIN: {"development": {CONF_SIMULATED_LIGHTS: True, CONF_SIMULATED_DEVICES: [device]}}}
    assert await async_setup_component(hass, DOMAIN, config)
    await hass.async_block_till_done()

    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 120
    assert state.attributes[attribute] == restored

    await hass.services.async_call(
        "light", SERVICE_TURN_ON, {ATTR_ENTITY_ID: entity_id, attribute: updated}, blocking=True
    )
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes[attribute] == updated
    await hass.services.async_call("light", SERVICE_TURN_OFF, {ATTR_ENTITY_ID: entity_id}, blocking=True)
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF
