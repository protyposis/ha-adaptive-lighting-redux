"""Integration tests: suspend on geometry loss and recovery."""

from __future__ import annotations

import datetime
import logging
from unittest.mock import AsyncMock, Mock, patch

import pytest
from astral import Observer
from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, setup_test_component_platform

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_CONTROLLER_NAME,
    CONF_DAYLIGHT_MAX,
    CONF_DAYLIGHT_MIN,
    CONF_EVENING_RAMP_MAX,
    CONF_EVENING_RAMP_MIN,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_MORNING_RAMP_MAX,
    CONF_MORNING_RAMP_MIN,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_EVENT,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_EVENT,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    DEFAULT_DAYLIGHT_MAX,
    DEFAULT_DAYLIGHT_MIN,
    DEFAULT_EVENING_RAMP_MAX,
    DEFAULT_EVENING_RAMP_MIN,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
    DEFAULT_MORNING_RAMP_MAX,
    DEFAULT_MORNING_RAMP_MIN,
    DEFAULT_OFFSET_MINUTES,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_SUNRISE_EVENT,
    DEFAULT_SUNSET_EVENT,
    DEFAULT_TRANSITION,
    DOMAIN,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
)
from custom_components.adaptive_lighting_redux.controller import SolarGeometry
from custom_components.adaptive_lighting_redux.light_adapter import LightAdapter

_CONTROLLER_OPTIONS: dict[str, object] = {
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
    CONF_SUNRISE_EVENT: DEFAULT_SUNRISE_EVENT.value,
    CONF_SUNSET_EVENT: DEFAULT_SUNSET_EVENT.value,
    CONF_DAYLIGHT_MIN: DEFAULT_DAYLIGHT_MIN.total_seconds() / 60,
    CONF_DAYLIGHT_MAX: DEFAULT_DAYLIGHT_MAX.total_seconds() / 60,
    CONF_MORNING_RAMP_MIN: DEFAULT_MORNING_RAMP_MIN.total_seconds() / 60,
    CONF_MORNING_RAMP_MAX: DEFAULT_MORNING_RAMP_MAX.total_seconds() / 60,
    CONF_EVENING_RAMP_MIN: DEFAULT_EVENING_RAMP_MIN.total_seconds() / 60,
    CONF_EVENING_RAMP_MAX: DEFAULT_EVENING_RAMP_MAX.total_seconds() / 60,
}


def _make_location(latitude: float = 52.0, longitude: float = 4.0) -> Observer:
    return Observer(latitude, longitude)


def _make_demo_light(unique_id: str, name: str) -> DemoLight:
    return DemoLight(
        unique_id=unique_id,
        device_name=name,
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )


async def _setup_integration(
    hass: HomeAssistant,
    lights: list[DemoLight],
    location: Observer | None = None,
) -> tuple[MockConfigEntry, list[str]]:
    setup_test_component_platform(hass, "light", lights)
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entity_ids: list[str] = []
    for light in lights:
        assert light.unique_id is not None
        eid = registry.async_get_entity_id("light", "test", light.unique_id)
        assert eid is not None
        entity_ids.append(eid)

    subentries_data = [
        {
            "subentry_type": SUBENTRY_TYPE_LIGHT,
            "title": lights[i].name,
            "unique_id": None,
            "data": {CONF_LIGHT_ENTITY_ID: entity_ids[i]},
        }
        for i in range(len(lights))
    ]

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Controller",
        data={CONF_CONTROLLER_NAME: "Test Controller"},
        options=_CONTROLLER_OPTIONS,
        subentries_data=subentries_data,
    )
    entry.add_to_hass(hass)

    mock_loc = location or _make_location()
    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=mock_loc,
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    return entry, entity_ids


async def test_suspend_on_geometry_loss(hass: HomeAssistant, caplog: pytest.LogCaptureFixture) -> None:
    """Geometry loss during a tick causes suspension; sensor reports 'suspended'."""
    with patch.object(LightAdapter, "async_apply", AsyncMock()) as mock_apply:
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("suspend_loss_a", "Suspend Loss A")],
        )

        controller = entry.runtime_data
        now = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
        clock = Mock(return_value=now)
        controller.adaptation_clock = clock

        # Sanity check: first tick with valid geometry does not suspend.
        mock_loc = _make_location()
        with patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            return_value=mock_loc,
        ):
            await controller._async_refresh_solar_events()
            controller._async_handle_interval(now)
            await hass.async_block_till_done()

        assert not controller.is_suspended

        # Force geometry loss.
        controller._solar_geometry = SolarGeometry()

        apply_call_count_before = mock_apply.call_count

        clock.return_value = now + datetime.timedelta(hours=1)
        with caplog.at_level(logging.INFO, logger="custom_components.adaptive_lighting_redux"):
            controller._async_handle_interval(now)
            await hass.async_block_till_done()

    assert controller.is_suspended is True
    assert controller._interval_unsubscriber is None

    # Sensor must report "suspended".
    subentry_id = next(iter(entry.subentries))
    sensor_uid = f"{subentry_id}_al_status"
    reg = er.async_get(hass)
    sensor_entity_id = reg.async_get_entity_id("sensor", DOMAIN, sensor_uid)
    assert sensor_entity_id is not None
    state = hass.states.get(sensor_entity_id)
    assert state is not None
    assert state.state == "suspended"

    # Log must contain the suspension message exactly once.
    suspend_records = [r for r in caplog.records if "Adaptive lighting suspended" in r.message]
    assert len(suspend_records) == 1

    # No light.turn_on calls after suspension.
    assert mock_apply.call_count == apply_call_count_before


async def test_resume_on_geometry_recovery(hass: HomeAssistant, caplog: pytest.LogCaptureFixture) -> None:
    """Firing EVENT_CORE_CONFIG_UPDATE with valid geometry resumes the controller."""
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("resume_config_a", "Resume Config A")],
        )

    controller = entry.runtime_data

    # Force suspended state.
    await controller._enter_suspension()
    assert controller.is_suspended is True
    assert controller._interval_unsubscriber is None

    mock_loc = _make_location()
    with (
        caplog.at_level(logging.INFO, logger="custom_components.adaptive_lighting_redux"),
        patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            return_value=mock_loc,
        ),
    ):
        hass.bus.async_fire(EVENT_CORE_CONFIG_UPDATE, {})
        await hass.async_block_till_done()

    assert controller.is_suspended is False
    assert controller._interval_unsubscriber is not None

    resume_records = [r for r in caplog.records if "Adaptive lighting resumed" in r.message]
    assert len(resume_records) == 1


async def test_resume_via_homeassistant_started(
    hass: HomeAssistant,
) -> None:
    """EVENT_HOMEASSISTANT_STARTED with valid geometry resumes a suspended controller."""
    demo_light = _make_demo_light("resume_started_a", "Resume Started A")
    setup_test_component_platform(hass, "light", [demo_light])
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert demo_light.unique_id is not None
    eid = registry.async_get_entity_id("light", "test", demo_light.unique_id)
    assert eid is not None

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Controller Started",
        data={CONF_CONTROLLER_NAME: "Test Controller Started"},
        options=_CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": demo_light.name,
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: eid},
            }
        ],
    )
    entry.add_to_hass(hass)

    # Set up with no location so solar events are unavailable.
    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            side_effect=ValueError("no location"),
        ),
        patch.object(LightAdapter, "async_apply", AsyncMock()),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    controller = entry.runtime_data

    # Force suspended state (geometry was unavailable at setup).
    await controller._enter_suspension()
    assert controller.is_suspended is True

    # Restore location and fire EVENT_HOMEASSISTANT_STARTED.
    mock_loc = _make_location()
    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=mock_loc,
    ):
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED, {})
        await hass.async_block_till_done()

    assert controller.is_suspended is False
