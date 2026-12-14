from __future__ import annotations

import datetime
from types import MappingProxyType
from unittest.mock import AsyncMock, Mock, patch

from astral import Observer
from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import ATTR_ENTITY_ID, EVENT_HOMEASSISTANT_STOP, SERVICE_TURN_ON, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, setup_test_component_platform

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_CONTROLLER_NAME,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_OVERRIDE_MAX_BRIGHTNESS,
    CONF_OVERRIDE_MAX_COLOR_TEMP,
    CONF_OVERRIDE_MIN_BRIGHTNESS,
    CONF_OVERRIDE_MIN_COLOR_TEMP,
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
from custom_components.adaptive_lighting_redux.controller import SolarGeometry
from custom_components.adaptive_lighting_redux.daylight_control import DaylightWindow
from custom_components.adaptive_lighting_redux.dispatcher import ControllerTick, ManualStateChanged, SleepModeChanged
from custom_components.adaptive_lighting_redux.light_adapter import LightAdapter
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

_MOCK_LOCATION = Observer(52.0, 4.0)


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
    *,
    light_options: dict[str, object] | None = None,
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
            "data": {CONF_LIGHT_ENTITY_ID: entity_ids[i], **(light_options or {})},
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
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=_MOCK_LOCATION,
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
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=_MOCK_LOCATION,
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
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            return_value=_MOCK_LOCATION,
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
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=_MOCK_LOCATION,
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
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=_MOCK_LOCATION,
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
    with (
        patch.object(LightAdapter, "async_apply", apply_mock),
        patch.object(controller, "_async_get_shared_adaptive_values", new_callable=AsyncMock) as compute,
    ):
        controller.dispatcher.dispatch(
            ControllerTick(
                now=tick_now,
                adaptation_time=tick_now,
                adaptive_values=AdaptiveValues(brightness_pct=50, color_temp_kelvin=4000, sun_position=0.0),
                transition=30,
            )
        )
        await hass.async_block_till_done()

    compute.assert_not_awaited()
    apply_mock.assert_awaited_once()
    assert apply_mock.await_args is not None
    assert apply_mock.await_args.args[0].service_data["color_temp_kelvin"] == 4000


async def test_adaptation_clock_drives_turn_on_refresh_and_ticks(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("UTC")
    entry, (light_id,) = await _setup_integration(
        hass,
        [_make_demo_light("coord_tick_payload", "Coord Tick Payload")],
        {
            **_CONTROLLER_OPTIONS,
            CONF_MIN_BRIGHTNESS: 15,
            CONF_MAX_BRIGHTNESS: 75,
            CONF_MIN_COLOR_TEMP: 3000,
            CONF_MAX_COLOR_TEMP: 5000,
        },
        light_options={
            CONF_OVERRIDE_MIN_BRIGHTNESS: 5,
            CONF_OVERRIDE_MAX_BRIGHTNESS: 90,
            CONF_OVERRIDE_MIN_COLOR_TEMP: 2500,
            CONF_OVERRIDE_MAX_COLOR_TEMP: 6000,
        },
    )
    controller = entry.runtime_data
    dispatched: list[ControllerTick] = []
    controller.dispatcher.subscribe(ControllerTick, dispatched.append)

    noon = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
    midnight = noon.replace(hour=0)
    wall_now = datetime.datetime.now(datetime.UTC) + datetime.timedelta(hours=1)
    clock = Mock(return_value=midnight)
    controller.adaptation_clock = clock
    window = DaylightWindow(
        effective_dawn=noon.replace(hour=3),
        effective_sunrise=noon.replace(hour=4),
        effective_sunset=noon.replace(hour=20),
        effective_dusk=noon.replace(hour=21),
    )
    controller._solar_geometry = SolarGeometry(real_window=window, user_window=window)

    with patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=12.5)):
        await hass.services.async_call("light", SERVICE_TURN_ON, {ATTR_ENTITY_ID: light_id}, blocking=True)
        await hass.async_block_till_done()
        night = hass.states.get(light_id)
        assert night is not None
        assert night.attributes["brightness"] == round(5 * 255 / 100)
        assert night.attributes["color_temp_kelvin"] == 2500

        clock.return_value = noon
        await controller.async_refresh()
        day = hass.states.get(light_id)
        assert day is not None
        assert day.attributes["brightness"] == round(90 * 255 / 100)
        assert day.attributes["color_temp_kelvin"] == 6000

        clock.return_value = midnight
        controller._async_handle_interval(wall_now)
        await hass.async_block_till_done()
        after_tick = hass.states.get(light_id)
        assert after_tick is not None
        assert after_tick.attributes["brightness"] == night.attributes["brightness"]
        assert after_tick.attributes["color_temp_kelvin"] == night.attributes["color_temp_kelvin"]

    assert len(dispatched) == 1
    tick = dispatched[0]
    assert tick.now == wall_now
    assert tick.preview_frame is None
    assert tick.adaptation_time == midnight
    assert tick.adaptive_values.sun_position == -1.0
    assert tick.adaptive_values.brightness_pct == 15
    assert tick.adaptive_values.color_temp_kelvin == 3000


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


async def test_controller_cancels_timers_on_hass_stop(hass: HomeAssistant) -> None:
    entry, _ = await _setup_integration(
        hass,
        [_make_demo_light("coord_stop", "Coord Stop")],
    )
    controller = entry.runtime_data

    assert controller._midnight_unsub is not None
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()

    assert controller._midnight_unsub is None
    assert controller._interval_unsubscriber is None
    assert not controller._schedule_timer_unsubs
