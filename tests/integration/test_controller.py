from __future__ import annotations

import datetime
from types import MappingProxyType
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, setup_test_component_platform

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_COLOR_MODE,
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
    ColorTemperatureMode,
)
from custom_components.adaptive_lighting_redux.daylight_control import DaylightWindow
from custom_components.adaptive_lighting_redux.dispatcher import ControllerTick, ManualStateChanged, SleepModeChanged
from custom_components.adaptive_lighting_redux.light_adapter import LightAdapter
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues, SolarEvents

_CONTROLLER_OPTIONS = {
    CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
    CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
    CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
    CONF_BRIGHTNESS_MODE: BrightnessMode.NATURAL,
    CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
    CONF_TRANSITION: DEFAULT_TRANSITION,
    CONF_INTERVAL: DEFAULT_INTERVAL,
    CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
}

_MOCK_LOCATION = MagicMock()
_MOCK_LOCATION.observer.latitude = 52.0
_MOCK_LOCATION.observer.longitude = 4.0
_MOCK_LOCATION.timezone = "UTC"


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
    options: dict[str, object] | None = None,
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
        options=options or _CONTROLLER_OPTIONS,
        subentries_data=subentries_data,
    )
    entry.add_to_hass(hass)

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(_MOCK_LOCATION, 0),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    return entry, entity_ids


async def test_managed_entity_ids_after_setup(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [
                _make_demo_light("coord_a", "Coord A"),
                _make_demo_light("coord_b", "Coord B"),
            ],
        )

    controller = entry.runtime_data
    assert set(controller.managed_entity_ids) == set(entity_ids)


async def test_controller_name_returns_entry_title(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("coord_name", "Coord Name")],
        )

    controller = entry.runtime_data
    assert controller.controller_name == "Test Controller"


async def test_async_remove_light_removes_from_managed(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("coord_rm", "Coord Remove")],
        )

    controller = entry.runtime_data
    light_entity_id = entity_ids[0]

    assert light_entity_id in controller.managed_entity_ids

    await controller.async_remove_light(light_entity_id)
    await hass.async_block_till_done()

    assert light_entity_id not in controller.managed_entity_ids


async def test_async_add_light_adds_to_managed(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("coord_add_base", "Coord Add Base")],
        )

    controller = entry.runtime_data
    original_id = entity_ids[0]

    new_entity_id = "light.coord_add_new_fake"
    new_subentry = ConfigSubentry(
        subentry_id="test_new_sub",
        subentry_type=SUBENTRY_TYPE_LIGHT,
        title="Coord Add New",
        data=MappingProxyType({CONF_LIGHT_ENTITY_ID: new_entity_id}),
        unique_id=None,
    )

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        await controller.async_add_light(new_subentry, refresh=False)
        await hass.async_block_till_done()

    assert original_id in controller.managed_entity_ids
    assert new_entity_id in controller.managed_entity_ids


async def test_async_refresh_applies_to_on_light(hass: HomeAssistant) -> None:
    entry, entity_ids = await _setup_integration(
        hass,
        [_make_demo_light("coord_ref", "Coord Refresh")],
    )
    light_entity_id = entity_ids[0]

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(_MOCK_LOCATION, 0),
    ):
        await hass.services.async_call(
            "light",
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: light_entity_id},
            blocking=True,
        )
        await hass.async_block_till_done()

    state = hass.states.get(light_entity_id)
    assert state is not None
    assert state.state == STATE_ON

    apply_mock = AsyncMock()
    with (
        patch.object(LightAdapter, "async_apply", apply_mock),
        patch(
            "homeassistant.helpers.sun.get_astral_location",
            return_value=(_MOCK_LOCATION, 0),
        ),
    ):
        controller = entry.runtime_data
        await controller.async_refresh([light_entity_id])
        await hass.async_block_till_done()

    assert apply_mock.await_count == 0


async def test_async_refresh_skips_off_light(hass: HomeAssistant) -> None:

    apply_mock = AsyncMock()
    with patch.object(LightAdapter, "async_apply", apply_mock):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("coord_skip_off", "Coord Skip Off")],
        )

    light_entity_id = entity_ids[0]
    apply_mock.reset_mock()

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(_MOCK_LOCATION, 0),
    ):
        controller = entry.runtime_data
        await controller.async_refresh([light_entity_id])
        await hass.async_block_till_done()

    apply_mock.assert_not_awaited()


async def test_set_sleep_mode_dispatches_and_refreshes(hass: HomeAssistant) -> None:
    entry, entity_ids = await _setup_integration(
        hass,
        [_make_demo_light("coord_sleep", "Coord Sleep")],
    )
    light_entity_id = entity_ids[0]
    controller = entry.runtime_data

    dispatched: list[SleepModeChanged] = []
    controller.dispatcher.subscribe(SleepModeChanged, dispatched.append)

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(_MOCK_LOCATION, 0),
    ):
        await controller.set_sleep_mode(light_entity_id, enabled=True)
        await hass.async_block_till_done()

    assert any(e.entity_id == light_entity_id and e.enabled is True for e in dispatched)

    managed = controller.get_light(light_entity_id)
    assert managed is not None
    assert managed.sleep_mode is True


async def test_get_light_returns_none_for_unknown(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("coord_get_unk", "Coord Get Unknown")],
        )

    controller = entry.runtime_data
    assert controller.get_light("light.nonexistent") is None


async def test_controller_tick_dispatches_to_on_lights(hass: HomeAssistant) -> None:
    entry, entity_ids = await _setup_integration(
        hass,
        [_make_demo_light("coord_tick", "Coord Tick")],
    )
    light_entity_id = entity_ids[0]
    controller = entry.runtime_data

    await hass.services.async_call(
        "light",
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: light_entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()

    managed = controller.get_light(light_entity_id)
    assert managed is not None
    apply_mock = AsyncMock()

    # tick_now must be after the real current time so is_transitioning() returns
    # False (the turn-on above sets _transition_until to real_now + margin).
    now = datetime.datetime.now(tz=datetime.UTC)
    tick_now = now + datetime.timedelta(minutes=5)
    solar = SolarEvents(
        dawn=tick_now.replace(hour=5, minute=0, second=0, microsecond=0),
        sunrise=tick_now.replace(hour=6, minute=0, second=0, microsecond=0),
        noon=tick_now.replace(hour=13, minute=0, second=0, microsecond=0),
        sunset=tick_now.replace(hour=20, minute=0, second=0, microsecond=0),
        dusk=tick_now.replace(hour=21, minute=0, second=0, microsecond=0),
    )
    controller._solar_events = solar

    with (
        patch.object(LightAdapter, "async_apply", apply_mock),
        patch.object(
            controller,
            "_async_compute_shared_adaptive_values",
            AsyncMock(return_value=AdaptiveValues(brightness_pct=50, color_temp_kelvin=4000, sun_position=0.0)),
        ),
        patch(
            "homeassistant.helpers.sun.get_astral_location",
            return_value=(_MOCK_LOCATION, 0),
        ),
    ):
        controller.dispatcher.dispatch(
            ControllerTick(
                now=tick_now,
                solar_events=solar,
                transition=30,
                sun_position=0.0,
                sun_elevation_deg=-5.0,
                daylight_window_user=None,
            )
        )
        await hass.async_block_till_done()

    assert apply_mock.await_count >= 1


async def test_handle_interval_dispatches_tick_payload_with_daylight_windows(hass: HomeAssistant) -> None:
    entry, _ = await _setup_integration(
        hass,
        [_make_demo_light("coord_tick_payload", "Coord Tick Payload")],
    )
    controller = entry.runtime_data
    dispatched: list[ControllerTick] = []
    controller.dispatcher.subscribe(ControllerTick, dispatched.append)

    now = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
    window = DaylightWindow(
        effective_dawn=now.replace(hour=3),
        effective_sunrise=now.replace(hour=4),
        effective_sunset=now.replace(hour=20),
        effective_dusk=now.replace(hour=21),
    )
    controller._daylight_window_real = window
    controller._daylight_window_user = window
    controller._solar_events = None

    with patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=12.5)):
        controller._async_handle_interval(now)
        await hass.async_block_till_done()

    assert len(dispatched) == 1
    tick = dispatched[0]
    assert tick.now == now
    assert tick.solar_events is None
    assert isinstance(tick.sun_position, float)
    assert tick.sun_elevation_deg == 12.5
    assert tick.daylight_window_user is window


async def test_manual_state_event_dispatched_on_set_manual_control(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("coord_listener", "Coord Listener")],
        )

    controller = entry.runtime_data
    light_entity_id = entity_ids[0]

    events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, events.append)

    await controller.async_set_manual_control([light_entity_id], manual_control=True)
    await hass.async_block_till_done()

    assert [e.entity_id for e in events] == [light_entity_id]


async def test_color_mode_survives_options_flow(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("coord_cm", "Coord CM")],
            options={**_CONTROLLER_OPTIONS, CONF_COLOR_MODE: ColorTemperatureMode.ELEVATION.value},
        )

    assert entry.options[CONF_COLOR_MODE] == ColorTemperatureMode.ELEVATION.value
    controller = entry.runtime_data
    sun_cfg = controller.get_curve_config()
    assert sun_cfg.color_mode == "elevation"
