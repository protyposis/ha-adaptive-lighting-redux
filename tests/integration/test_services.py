from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from unittest.mock import AsyncMock, patch

import probatio
import pytest
from astral import Observer
from freezegun import freeze_time
from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.helpers.translation import async_get_translations
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, setup_test_component_platform

from custom_components.adaptive_lighting_redux import horizon_cache
from custom_components.adaptive_lighting_redux.clock import PlaybackClock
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
    CONF_SUNRISE_EVENT,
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
    SERVICE_PREVIEW,
    SERVICE_SET_MANUAL_CONTROL,
    SERVICE_SET_SCHEDULE,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
)
from custom_components.adaptive_lighting_redux.controller import SolarGeometry
from custom_components.adaptive_lighting_redux.dispatcher import AdaptiveValuesUpdated, ControllerTick
from custom_components.adaptive_lighting_redux.horizon import HorizonProfile
from custom_components.adaptive_lighting_redux.light_adapter import LightAdapter
from custom_components.adaptive_lighting_redux.sun_events import SunEventId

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
_PREVIEW_TEST_NOON = datetime(2026, 6, 21, 12, tzinfo=UTC)


def _light_state(hass: HomeAssistant, entity_id: str) -> State:
    state = hass.states.get(entity_id)
    assert state is not None
    return state


async def test_set_manual_control_missing_target_has_translation(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, DOMAIN, {})

    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"manual_control": True},
            blocking=True,
        )

    assert error.value.translation_domain == DOMAIN
    translations = await async_get_translations(hass, "en", "exceptions", {DOMAIN})
    key = f"component.{DOMAIN}.exceptions.{error.value.translation_key}.message"
    assert translations.get(key)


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
    *,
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
        options={**_CONTROLLER_OPTIONS, **(options or {})},
        subentries_data=subentries_data,
    )
    entry.add_to_hass(hass)

    hass.config.latitude = _MOCK_LOCATION.latitude
    hass.config.longitude = _MOCK_LOCATION.longitude
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    return entry, entity_ids


async def test_set_manual_control_true_marks_light_manual(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("svc_mc_true", "Service MC True")],
        )

    light_entity_id = entity_ids[0]
    managed = entry.runtime_data.get_light(light_entity_id)
    assert managed is not None

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: [light_entity_id], "manual_control": True},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert managed.manual.brightness_manual is True
    assert managed.manual.color_manual is True


async def test_set_manual_control_false_clears_manual_flags(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("svc_mc_false", "Service MC False")],
        )

    light_entity_id = entity_ids[0]
    managed = entry.runtime_data.get_light(light_entity_id)
    assert managed is not None

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: [light_entity_id], "manual_control": True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert managed.manual.brightness_manual is True

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: [light_entity_id], "manual_control": False},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert managed.manual.brightness_manual is False
    assert managed.manual.color_manual is False


async def test_set_manual_control_ignores_unknown_entity_in_mixed_targets(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("svc_mc_unk", "Service MC Unknown")],
        )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: ["light.not_managed", *entity_ids], "manual_control": True},
        blocking=True,
    )
    await hass.async_block_till_done()
    managed = entry.runtime_data.get_light(entity_ids[0])
    assert managed is not None
    assert managed.manual.brightness_manual


async def test_set_manual_control_two_lights_independent(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [
                _make_demo_light("svc_mc_ind_a", "Service MC Ind A"),
                _make_demo_light("svc_mc_ind_b", "Service MC Ind B"),
            ],
        )

    managed_a = entry.runtime_data.get_light(entity_ids[0])
    managed_b = entry.runtime_data.get_light(entity_ids[1])
    assert managed_a is not None
    assert managed_b is not None

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: [entity_ids[0]], "manual_control": True},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert managed_a.manual.brightness_manual is True
    assert managed_b.manual.brightness_manual is False


async def test_services_registered_after_setup(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        await _setup_integration(
            hass,
            [_make_demo_light("svc_reg", "Service Reg")],
        )

    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)


async def test_services_survive_last_controller_unload(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("svc_unreg", "Service Unreg")],
        )

    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)
    assert hass.services.has_service(DOMAIN, SERVICE_SET_SCHEDULE)
    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"controller_id": entry.entry_id, "manual_control": True},
            blocking=True,
        )
    assert error.value.translation_key == "no_managed_target"

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {"controller_id": entry.entry_id, "manual_control": True},
        blocking=True,
    )


async def test_preview_held_time_applies_on_turn_on_and_restores_real_time(hass: HomeAssistant) -> None:
    with freeze_time(_PREVIEW_TEST_NOON, real_asyncio=True):
        await hass.config.async_set_time_zone("UTC")
        _, (selected, other) = await _setup_integration(
            hass, [_make_demo_light("preview_a", "Preview A"), _make_demo_light("preview_b", "Preview B")]
        )
        await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: other}, blocking=True)
        noon = _light_state(hass, other)
        assert _light_state(hass, selected).state == "off"

        loop_time = hass.loop.time
        offset = 0.0
        with patch.object(hass.loop, "time", side_effect=lambda: loop_time() + offset):
            await hass.services.async_call(
                DOMAIN, SERVICE_PREVIEW, {ATTR_ENTITY_ID: selected, "start_time": "00:00"}, blocking=True
            )
            await hass.async_block_till_done()
            assert _light_state(hass, selected).state == "off"
            for action in ("turn_on", "toggle"):
                await hass.services.async_call("light", action, {ATTR_ENTITY_ID: selected}, blocking=True)
                await hass.async_block_till_done()
                night = _light_state(hass, selected)
                assert night.state == "on"
                assert night.attributes["brightness"] < noon.attributes["brightness"]
                assert night.attributes["color_temp_kelvin"] < noon.attributes["color_temp_kelvin"]
                if action == "turn_on":
                    await hass.services.async_call("light", "turn_off", {ATTR_ENTITY_ID: selected}, blocking=True)
                    await hass.async_block_till_done()
                    assert _light_state(hass, selected).state == "off"

            offset = 31
            await asyncio.sleep(0)
            await hass.async_block_till_done()
            restored = _light_state(hass, selected)
            assert restored.state == "on"
            assert restored.attributes["brightness"] == noon.attributes["brightness"]
            assert restored.attributes["color_temp_kelvin"] == noon.attributes["color_temp_kelvin"]
            assert hass.states.get(other) is noon


async def test_preview_uses_selected_dates_solar_curve_without_changing_live_adaptation(hass: HomeAssistant) -> None:
    with freeze_time("2026-12-21 18:00:00", real_asyncio=True):
        zone = "Europe/Amsterdam"
        await hass.config.async_set_time_zone(zone)
        entry, (selected, other) = await _setup_integration(
            hass, [_make_demo_light("date_a", "Date A"), _make_demo_light("date_b", "Date B")]
        )
        await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: [selected, other]}, blocking=True)
        await hass.async_block_till_done()
        winter = _light_state(hass, other)

        await hass.services.async_call(
            DOMAIN,
            SERVICE_PREVIEW,
            {ATTR_ENTITY_ID: selected, "date": "2027-06-21", "start_time": "19:00"},
            blocking=True,
        )
        await hass.async_block_till_done()
        summer = _light_state(hass, selected)
        assert summer.attributes["brightness"] > winter.attributes["brightness"]
        assert summer.attributes["color_temp_kelvin"] > winter.attributes["color_temp_kelvin"]

        await hass.services.async_call("light", "turn_off", {ATTR_ENTITY_ID: selected}, blocking=True)
        await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: selected}, blocking=True)
        turned_back_on = _light_state(hass, selected)
        assert turned_back_on.attributes["brightness"] == summer.attributes["brightness"]
        assert turned_back_on.attributes["color_temp_kelvin"] == summer.attributes["color_temp_kelvin"]
        assert hass.states.get(other) is winter
        assert hass.config.time_zone == zone

        controller = entry.runtime_data
        controller.adaptation_clock = lambda: datetime(2027, 6, 21, 17, tzinfo=UTC)
        await controller._async_refresh_solar_events()
        await controller.async_refresh([other])
        same_time = _light_state(hass, other)
        assert same_time.attributes["brightness"] == summer.attributes["brightness"]
        assert same_time.attributes["color_temp_kelvin"] == summer.attributes["color_temp_kelvin"]


async def test_held_preview_rebuilds_solar_geometry_after_settings_change(hass: HomeAssistant) -> None:
    with freeze_time(_PREVIEW_TEST_NOON, real_asyncio=True):
        await hass.config.async_set_time_zone("UTC")
        entry, (light_id,) = await _setup_integration(hass, [_make_demo_light("preview_config", "Preview Config")])
        await hass.services.async_call(
            DOMAIN,
            SERVICE_PREVIEW,
            {ATTR_ENTITY_ID: light_id, "date": "2027-06-21", "start_time": "04:00"},
            blocking=True,
        )
        await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: light_id}, blocking=True)
        await hass.async_block_till_done()
        original_brightness = _light_state(hass, light_id).attributes["brightness"]
        controller = entry.runtime_data
        frame = controller._preview_frame_for(light_id)
        assert frame is not None

        hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_SUNRISE_OFFSET_MINUTES: 120})
        await hass.async_block_till_done()

        updated_frame = controller._preview_frame_for(light_id)
        assert updated_frame is not None and updated_frame.at == frame.at
        assert updated_frame is not frame
        assert _light_state(hass, light_id).attributes["brightness"] < original_brightness


async def test_preview_uses_fallback_while_terrain_loads_then_refreshes_its_solar_geometry(hass: HomeAssistant) -> None:
    fetch_started = asyncio.Event()
    allow_fetch = asyncio.Event()

    async def fetch_profile(*_args: object) -> HorizonProfile:
        fetch_started.set()
        await allow_fetch.wait()
        return HorizonProfile((0.0, 180.0), (15.0, 15.0))

    with (
        freeze_time(_PREVIEW_TEST_NOON, real_asyncio=True),
        patch.object(horizon_cache, "async_fetch_pvgis_horizon", side_effect=fetch_profile) as fetch,
    ):
        await hass.config.async_set_time_zone("UTC")
        preview_day = date(2027, 6, 21)
        try:
            async with asyncio.timeout(5):
                entry, (light_id,) = await _setup_integration(
                    hass,
                    [_make_demo_light("horizon_preview", "Horizon Preview")],
                    options={CONF_SUNRISE_EVENT: SunEventId.VISIBLE_SUNRISE},
                )
                await fetch_started.wait()
            controller = entry.runtime_data
            await hass.services.async_call(
                DOMAIN,
                SERVICE_PREVIEW,
                {ATTR_ENTITY_ID: light_id, "date": preview_day.isoformat(), "start_time": "04:00"},
                blocking=True,
            )
            preview = controller._preview
            assert preview is not None and not preview.solar_by_day
            await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: light_id}, blocking=True)
            await hass.async_block_till_done()
            fallback = preview.solar_by_day[preview_day]
            assert fallback.events is not None and fallback.events.visible_sunrise is None
            fallback_brightness = _light_state(hass, light_id).attributes["brightness"]
        finally:
            allow_fetch.set()
        await hass.async_block_till_done(wait_background_tasks=True)
        fetch.assert_awaited_once()
        live_events = controller._solar_geometry.events
        assert live_events is not None and live_events.visible_sunrise is not None
        preview = controller._preview
        assert preview is not None
        updated = preview.solar_by_day[preview_day]
        assert updated.events is not None and updated.events.visible_sunrise is not None
        assert _light_state(hass, light_id).attributes["brightness"] < fallback_brightness


@pytest.mark.parametrize("replace_preview", [False, True])
async def test_preview_turn_on_uses_new_frame_if_geometry_spans_a_frame_boundary(
    hass: HomeAssistant, replace_preview: bool
) -> None:
    with freeze_time(_PREVIEW_TEST_NOON, real_asyncio=True):
        await hass.config.async_set_time_zone("UTC")
        entry, (light_id,) = await _setup_integration(hass, [_make_demo_light("preview_pending", "Preview Pending")])
        controller = entry.runtime_data
        calculate_solar = controller._async_calculate_solar_geometry
        started = asyncio.Event()
        release = asyncio.Event()

        async def delayed_geometry(day: date, zone: tzinfo) -> SolarGeometry:
            started.set()
            await release.wait()
            return await calculate_solar(day, zone)

        await hass.services.async_call(
            DOMAIN, SERVICE_PREVIEW, {ATTR_ENTITY_ID: light_id, "end_time": "12:00"}, blocking=True
        )
        with (
            patch.object(controller, "_async_calculate_solar_geometry", side_effect=delayed_geometry) as geometry,
            patch.object(
                controller,
                "_async_compute_shared_adaptive_values",
                wraps=controller._async_compute_shared_adaptive_values,
            ) as compute,
        ):
            turn_on = hass.async_create_task(
                hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: light_id}, blocking=True)
            )
            await started.wait()
            if replace_preview:
                await hass.services.async_call(
                    DOMAIN, SERVICE_PREVIEW, {ATTR_ENTITY_ID: light_id, "start_time": "12:00"}, blocking=True
                )
            else:
                controller.advance_preview(_PREVIEW_TEST_NOON, _PREVIEW_TEST_NOON, transition=1)
            diagnostics = hass.async_create_task(controller.async_get_current_adaptive_values(light_id))
            release.set()
            await turn_on
            assert await diagnostics is not None
            await hass.async_block_till_done()

            assert geometry.await_count == (2 if replace_preview else 1)
            compute.assert_awaited_once()
            assert _light_state(hass, light_id).attributes["brightness"] > 200


async def test_preview_and_live_ticks_update_only_lights_using_their_clock(hass: HomeAssistant) -> None:
    with freeze_time(_PREVIEW_TEST_NOON, real_asyncio=True):
        await hass.config.async_set_time_zone("UTC")
        entry, (selected, other) = await _setup_integration(
            hass, [_make_demo_light("tick_a", "Tick A"), _make_demo_light("tick_b", "Tick B")]
        )
        await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: [selected, other]}, blocking=True)
        await hass.async_block_till_done()
        daytime = _light_state(hass, other).attributes["brightness"]

        controller = entry.runtime_data
        ticks: list[ControllerTick] = []
        live_values: list[AdaptiveValuesUpdated] = []
        controller.dispatcher.subscribe(ControllerTick, ticks.append)
        controller.dispatcher.subscribe(AdaptiveValuesUpdated, live_values.append)
        loop_time = hass.loop.time
        offset = 0.0
        with patch.object(hass.loop, "time", side_effect=lambda: loop_time() + offset):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_PREVIEW,
                {ATTR_ENTITY_ID: selected, "end_time": "12:00", "duration": 4},
                blocking=True,
            )
            await hass.async_block_till_done()
            nighttime = _light_state(hass, selected).attributes["brightness"]
            assert nighttime < daytime
            assert ticks[-1].transition == 0

            offset = 3.3
            await asyncio.sleep(0)
            await hass.async_block_till_done()
            assert ticks[-1].preview_frame is not None
            assert ticks[-1].adaptation_time == _PREVIEW_TEST_NOON
            assert ticks[-1].transition == 1
            assert _light_state(hass, selected).attributes["brightness"] == daytime
            assert _light_state(hass, other).attributes["brightness"] == daytime
            assert not live_values

            controller.adaptation_clock = lambda: _PREVIEW_TEST_NOON.replace(hour=0)
            controller._async_handle_interval(_PREVIEW_TEST_NOON + timedelta(minutes=5))
            await hass.async_block_till_done()
            assert ticks[-1].preview_frame is None
            assert _light_state(hass, selected).attributes["brightness"] == daytime
            assert _light_state(hass, other).attributes["brightness"] == nighttime
            assert len(live_values) == 1


@pytest.mark.parametrize(
    ("day", "error_key"),
    [("2027-03-14", "preview_time_nonexistent"), ("9999-12-31", "preview_date_out_of_range")],
)
async def test_preview_rejects_invalid_local_dates_and_times(hass: HomeAssistant, day: str, error_key: str) -> None:
    await hass.config.async_set_time_zone("America/Los_Angeles")
    entry, _ = await _setup_integration(hass, [_make_demo_light("date_dst", "Date DST")])

    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_PREVIEW,
            {"controller_id": entry.entry_id, "date": day, "start_time": "02:30"},
            blocking=True,
        )
    assert error.value.translation_key == error_key


async def test_preview_playback_advances_and_is_replaced_by_a_new_preview(hass: HomeAssistant) -> None:
    with freeze_time(_PREVIEW_TEST_NOON, real_asyncio=True):
        await hass.config.async_set_time_zone("UTC")
        entry, (first, second) = await _setup_integration(
            hass, [_make_demo_light("play_a", "Play A"), _make_demo_light("play_b", "Play B")]
        )
        await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: [first, second]}, blocking=True)
        await hass.async_block_till_done()
        daytime_brightness = _light_state(hass, first).attributes["brightness"]

        controller = entry.runtime_data
        loop_time = hass.loop.time
        offset = 0.0
        with (
            patch.object(hass.loop, "time", side_effect=lambda: loop_time() + offset),
            patch.object(PlaybackClock, "frame", autospec=True, side_effect=PlaybackClock.frame) as sample_frame,
            patch.object(
                controller, "_async_calculate_solar_geometry", wraps=controller._async_calculate_solar_geometry
            ) as calculate_solar,
            patch.object(
                controller,
                "_async_compute_shared_adaptive_values",
                wraps=controller._async_compute_shared_adaptive_values,
            ) as compute,
        ):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_PREVIEW,
                {ATTR_ENTITY_ID: first, "controller_id": entry.entry_id, "end_time": "00:00", "duration": 8},
                blocking=True,
            )
            await hass.async_block_till_done()
            sample_frame.assert_called_once()
            night_brightness = _light_state(hass, first).attributes["brightness"]
            assert night_brightness < daytime_brightness
            assert _light_state(hass, second).attributes["brightness"] == night_brightness
            assert [args.args[0] for args in calculate_solar.await_args_list] == [date(2026, 6, 21)]

            await hass.services.async_call("light", "turn_off", {ATTR_ENTITY_ID: second}, blocking=True)
            offset = 3.5
            await asyncio.sleep(0)
            await hass.async_block_till_done()
            assert _light_state(hass, first).attributes["brightness"] == daytime_brightness
            assert _light_state(hass, second).state == "off"
            await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: second}, blocking=True)
            assert _light_state(hass, second).attributes["brightness"] == daytime_brightness
            assert [call.args[0] for call in compute.await_args_list if call.kwargs.get("solar") is not None] == [
                _PREVIEW_TEST_NOON.replace(hour=0),
                _PREVIEW_TEST_NOON,
            ]

            offset = 7.3
            await asyncio.sleep(0)
            await hass.async_block_till_done()
            assert _light_state(hass, first).attributes["brightness"] == night_brightness
            assert _light_state(hass, second).attributes["brightness"] == night_brightness
            assert [args.args[0] for args in calculate_solar.await_args_list] == [
                date(2026, 6, 21),
                date(2026, 6, 22),
            ]

            await hass.services.async_call(
                DOMAIN, SERVICE_PREVIEW, {ATTR_ENTITY_ID: first, "end_time": "00:01"}, blocking=True
            )
            await hass.async_block_till_done()
            assert _light_state(hass, first).attributes["brightness"] == night_brightness
            assert _light_state(hass, second).attributes["brightness"] == daytime_brightness

            offset = 8.5
            await asyncio.sleep(0)
            await hass.async_block_till_done()
            assert _light_state(hass, first).attributes["brightness"] == night_brightness

            offset = 37.6
            await asyncio.sleep(0)
            await hass.async_block_till_done()
            assert controller._preview_frame_for(first) is None
            assert controller._preview is None
            assert _light_state(hass, first).attributes["brightness"] == daytime_brightness


async def test_concurrent_preview_requests_leave_the_latest_preview_running(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("UTC")
    entry, (light_id,) = await _setup_integration(hass, [_make_demo_light("concurrent_preview", "Concurrent Preview")])

    await asyncio.gather(
        *(
            hass.services.async_call(
                DOMAIN, SERVICE_PREVIEW, {ATTR_ENTITY_ID: light_id, "start_time": start_time}, blocking=True
            )
            for start_time in ("00:00", "12:00")
        )
    )
    controller = entry.runtime_data
    frame = controller._preview_frame_for(light_id)
    assert frame is not None and frame.at.hour == 12


@pytest.mark.parametrize(("version", "development_mode"), [("0.0.0-pr.88.abcdef0", False), ("2.0.1", True)])
async def test_preview_debug_settings_require_development_mode_marker(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, version: str, development_mode: bool
) -> None:
    integration = await async_get_integration(hass, DOMAIN)
    monkeypatch.setitem(integration.manifest, "version", version)
    if development_mode:
        marker = Path(hass.config.path(".alx-dev-mode-enabled"))
        await hass.async_add_executor_job(marker.touch)
    assert await async_setup_component(hass, DOMAIN, {})
    fields = (await async_get_all_descriptions(hass))[DOMAIN][SERVICE_PREVIEW]["fields"]
    entry, (light_id,) = await _setup_integration(hass, [_make_demo_light("debug_preview", "Debug Preview")])
    controller = entry.runtime_data
    overrides = {"debug_playback_frequency": 2, "debug_playback_transition": 0.1}
    request = {ATTR_ENTITY_ID: light_id, "end_time": "12:00", "duration": 4, **overrides}

    if not development_mode:
        assert not fields.keys() & overrides.keys()
        with pytest.raises(probatio.Invalid):
            await hass.services.async_call(DOMAIN, SERVICE_PREVIEW, request, blocking=True)
        return

    assert fields.keys() >= overrides.keys()
    assert all("Debug" in fields[field]["name"] for field in overrides)
    assert all("Development mode only" in fields[field]["description"] for field in overrides)
    for field in overrides:
        with pytest.raises(probatio.Invalid):
            await hass.services.async_call(DOMAIN, SERVICE_PREVIEW, {**request, field: -1}, blocking=True)
    with patch.object(controller, "advance_preview", wraps=controller.advance_preview) as advance:
        await hass.services.async_call(DOMAIN, SERVICE_PREVIEW, request, blocking=True)
        advance.assert_called_once()
        assert advance.call_args.kwargs["transition"] == 0

        loop_time = hass.loop.time
        with patch.object(hass.loop, "time", side_effect=lambda: loop_time() + 0.5):
            await asyncio.sleep(0)
            await hass.async_block_till_done()
        assert advance.call_count == 2
        assert advance.call_args.kwargs["transition"] == 0.1


@pytest.mark.parametrize("sleep_time", ["22:00", "00:00"])
async def test_preview_simulates_sleep_without_toggling_it_and_ends_on_disable(
    hass: HomeAssistant, sleep_time: str
) -> None:
    with freeze_time(_PREVIEW_TEST_NOON, real_asyncio=True):
        await hass.config.async_set_time_zone("UTC")
        entry, (light,) = await _setup_integration(hass, [_make_demo_light("preview_sleep", "Preview Sleep")])
        controller_switch = "switch.test_controller_adaptive_lighting"
        sleep_switch = "switch.test_controller_sleep_mode"
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_SCHEDULE,
            {
                ATTR_ENTITY_ID: controller_switch,
                "wake_time": "07:00",
                "sleep_time": sleep_time,
                "auto_sleep_mode": True,
            },
            blocking=True,
        )
        await hass.async_block_till_done()
        await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: light}, blocking=True)
        noon_brightness = _light_state(hass, light).attributes["brightness"]

        await hass.services.async_call(
            DOMAIN,
            SERVICE_PREVIEW,
            {"controller_id": entry.entry_id, "start_time": "02:00", "duration": 300},
            blocking=True,
        )
        await hass.async_block_till_done()
        attrs = _light_state(hass, light).attributes
        assert attrs["color_temp_kelvin"] == max(DEFAULT_SLEEP_COLOR_TEMP, attrs["min_color_temp_kelvin"])
        assert hass.states.is_state(sleep_switch, "off")

        await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: controller_switch}, blocking=True)
        await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: controller_switch}, blocking=True)
        await hass.async_block_till_done()
        assert _light_state(hass, light).attributes["brightness"] == noon_brightness

        await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: controller_switch}, blocking=True)
        await hass.services.async_call(DOMAIN, SERVICE_PREVIEW, {ATTR_ENTITY_ID: light}, blocking=True)
        await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: controller_switch}, blocking=True)
        await hass.async_block_till_done()
        assert _light_state(hass, light).attributes["brightness"] == noon_brightness


@pytest.mark.parametrize(
    ("data", "error_key"),
    [
        ({"duration": 301}, "preview_duration_invalid"),
        ({"duration": 0}, "preview_duration_invalid"),
        ({}, "manual_control_target_required"),
        ({ATTR_ENTITY_ID: "light.not_attached"}, "no_managed_target"),
    ],
)
async def test_preview_rejects_invalid_duration_or_targets(
    hass: HomeAssistant, data: dict[str, object], error_key: str
) -> None:
    assert await async_setup_component(hass, DOMAIN, {})

    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(DOMAIN, SERVICE_PREVIEW, data, blocking=True)

    assert error.value.translation_key == error_key
