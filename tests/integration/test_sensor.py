from __future__ import annotations

import logging
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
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
)
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues

_CONTROLLER_OPTIONS = {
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
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(entry_with_light.entry_id)
        await hass.async_block_till_done()

    subentry_id = next(iter(entry_with_light.subentries))
    sensor_uid = f"{subentry_id}_al_status"
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, sensor_uid) is not None


async def test_sensor_state_idle(hass: HomeAssistant, entry_with_light: MockConfigEntry) -> None:
    hass.states.async_set("light.living_room", STATE_OFF)
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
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


async def test_status_sensor_tracks_light_availability(
    hass: HomeAssistant, entry_with_light: MockConfigEntry, caplog: pytest.LogCaptureFixture
) -> None:
    light_id = "light.living_room"
    caplog.set_level(logging.INFO, logger="custom_components.adaptive_lighting_redux.controller")
    assert await hass.config_entries.async_setup(entry_with_light.entry_id)
    await hass.async_block_till_done()
    subentry_id = next(iter(entry_with_light.subentries))
    sensor_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{subentry_id}_al_status")
    assert sensor_id is not None
    initial = hass.states.get(sensor_id)
    assert initial is not None and initial.state == STATE_UNAVAILABLE

    hass.states.async_set(light_id, STATE_OFF)
    await hass.async_block_till_done()
    state = hass.states.get(sensor_id)
    assert state is not None and state.state == "idle"
    caplog.clear()

    for sequence in range(2):
        hass.states.async_set(light_id, STATE_UNAVAILABLE, {"sequence": sequence})
        await hass.async_block_till_done()
        state = hass.states.get(sensor_id)
        assert state is not None and state.state == STATE_UNAVAILABLE

    hass.states.async_set(light_id, STATE_OFF)
    await hass.async_block_till_done()
    state = hass.states.get(sensor_id)
    assert state is not None and state.state == "idle"
    assert caplog.messages.count(f"{light_id} became unavailable") == 1
    assert caplog.messages.count(f"{light_id} is available again") == 1


async def test_adaptation_sensors_registered_but_disabled_by_default(
    hass: HomeAssistant, entry_with_light: MockConfigEntry
) -> None:
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(entry_with_light.entry_id)
        await hass.async_block_till_done()

    registry = er.async_get(hass)
    entry_id = entry_with_light.entry_id
    brightness_entity = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_adaptation_brightness")
    color_entity = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_adaptation_color_temperature")
    assert brightness_entity is not None
    assert color_entity is not None
    brightness_entry = registry.async_get(brightness_entity)
    color_entry = registry.async_get(color_entity)
    assert brightness_entry is not None and brightness_entry.disabled
    assert color_entry is not None and color_entry.disabled
    assert hass.states.get(brightness_entity) is None


async def test_adaptation_sensor_publishes_tick_value_when_enabled(
    hass: HomeAssistant, entry_with_light: MockConfigEntry
) -> None:
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(entry_with_light.entry_id)
        await hass.async_block_till_done()

    registry = er.async_get(hass)
    entry_id = entry_with_light.entry_id
    brightness_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_adaptation_brightness")
    color_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_adaptation_color_temperature")
    assert brightness_id is not None
    assert color_id is not None

    registry.async_update_entity(brightness_id, disabled_by=None)
    registry.async_update_entity(color_id, disabled_by=None)
    await hass.config_entries.async_reload(entry_with_light.entry_id)
    await hass.async_block_till_done()

    controller = entry_with_light.runtime_data
    brightness_state = hass.states.get(brightness_id)
    color_state = hass.states.get(color_id)
    assert brightness_state is not None
    assert color_state is not None
    assert int(brightness_state.state) > 0
    assert int(color_state.state) >= DEFAULT_MIN_COLOR_TEMP

    controller._async_handle_interval(dt_util.utcnow())
    await hass.async_block_till_done()

    brightness_state = hass.states.get(brightness_id)
    color_state = hass.states.get(color_id)
    assert brightness_state is not None
    assert color_state is not None
    assert int(brightness_state.state) > 0
    assert int(color_state.state) >= DEFAULT_MIN_COLOR_TEMP


async def test_adaptation_sensors_seeded_at_startup(hass: HomeAssistant, entry_with_light: MockConfigEntry) -> None:
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(entry_with_light.entry_id)
        await hass.async_block_till_done()

    registry = er.async_get(hass)
    entry_id = entry_with_light.entry_id
    brightness_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_adaptation_brightness")
    color_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_adaptation_color_temperature")
    assert brightness_id is not None
    assert color_id is not None

    registry.async_update_entity(brightness_id, disabled_by=None)
    registry.async_update_entity(color_id, disabled_by=None)
    await hass.config_entries.async_reload(entry_with_light.entry_id)
    await hass.async_block_till_done()

    brightness_state = hass.states.get(brightness_id)
    color_state = hass.states.get(color_id)
    assert brightness_state is not None
    assert color_state is not None
    assert int(brightness_state.state) > 0
    assert int(color_state.state) >= DEFAULT_MIN_COLOR_TEMP


async def test_adaptation_sensor_uses_controller_computed_values(
    hass: HomeAssistant, entry_with_light: MockConfigEntry
) -> None:
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(entry_with_light.entry_id)
        await hass.async_block_till_done()

    registry = er.async_get(hass)
    entry_id = entry_with_light.entry_id
    brightness_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_adaptation_brightness")
    color_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_adaptation_color_temperature")
    assert brightness_id is not None
    assert color_id is not None

    registry.async_update_entity(brightness_id, disabled_by=None)
    registry.async_update_entity(color_id, disabled_by=None)
    await hass.config_entries.async_reload(entry_with_light.entry_id)
    await hass.async_block_till_done()

    controller = entry_with_light.runtime_data
    computed = [
        AdaptiveValues(brightness_pct=12, color_temp_kelvin=3100, sun_position=-0.5),
        AdaptiveValues(brightness_pct=87, color_temp_kelvin=5400, sun_position=0.5),
    ]
    with patch.object(
        controller,
        "_async_compute_shared_adaptive_values",
        AsyncMock(side_effect=computed),
    ):
        controller._invalidate_shared_adaptive_values_cache()
        controller._async_handle_interval(dt_util.utcnow())
        await hass.async_block_till_done()
        brightness_state = hass.states.get(brightness_id)
        color_state = hass.states.get(color_id)
        assert brightness_state is not None
        assert color_state is not None
        assert brightness_state.state == "12"
        assert color_state.state == "3100"

        controller._invalidate_shared_adaptive_values_cache()
        controller._async_handle_interval(dt_util.utcnow())
        await hass.async_block_till_done()
        brightness_state = hass.states.get(brightness_id)
        color_state = hass.states.get(color_id)
        assert brightness_state is not None
        assert color_state is not None
        assert brightness_state.state == "87"
        assert color_state.state == "5400"
