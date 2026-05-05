from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_CONTROLLER_NAME,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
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
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    BrightnessMode,
)

_CONTROLLER_OPTIONS = {
    CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
    CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
    CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
    CONF_BRIGHTNESS_MODE: BrightnessMode.DEFAULT,
    CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
    CONF_TRANSITION: DEFAULT_TRANSITION,
    CONF_INTERVAL: DEFAULT_INTERVAL,
    CONF_ADAPT_MODE: AdaptMode.ADAPT_UNSPECIFIED,
}


@pytest.fixture
def entry_with_light(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Controller",
        data={CONF_CONTROLLER_NAME: "Test Controller"},
        options=_CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Living room",
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: "light.living_room"},
            }
        ],
    )
    entry.add_to_hass(hass)
    return entry


async def test_sensor_entity_registered(hass: HomeAssistant, entry_with_light: MockConfigEntry) -> None:
    with patch("homeassistant.helpers.sun.get_astral_location"):
        await hass.config_entries.async_setup(entry_with_light.entry_id)
        await hass.async_block_till_done()

    subentry_id = next(iter(entry_with_light.subentries))
    sensor_uid = f"{subentry_id}_al_status"
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, sensor_uid) is not None


async def test_sensor_state_idle(hass: HomeAssistant, entry_with_light: MockConfigEntry) -> None:
    with patch("homeassistant.helpers.sun.get_astral_location"):
        await hass.config_entries.async_setup(entry_with_light.entry_id)
        await hass.async_block_till_done()

    subentry_id = next(iter(entry_with_light.subentries))
    sensor_uid = f"{subentry_id}_al_status"
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, sensor_uid)
    assert entity_id is not None

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "idle"
