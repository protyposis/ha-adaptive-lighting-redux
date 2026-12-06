from __future__ import annotations

from datetime import time
from unittest.mock import AsyncMock, patch

import pytest
from astral import Observer
from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, setup_test_component_platform

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_AUTO_SLEEP_MODE,
    CONF_CONTROLLER_NAME,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SLEEP_TIME,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    CONF_WAKE_TIME,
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
    SERVICE_SET_MANUAL_CONTROL,
    SERVICE_SET_SCHEDULE,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
)
from custom_components.adaptive_lighting_redux.light_adapter import LightAdapter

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


@pytest.mark.parametrize(
    ("service", "fields"),
    [
        (SERVICE_SET_SCHEDULE, {"entity_id": ["light.unmanaged"], "wake_time": "07:00"}),
        (SERVICE_SET_MANUAL_CONTROL, {"entity_id": ["light.unmanaged"], "manual_control": True}),
    ],
)
async def test_actions_reject_unmanaged_targets(hass: HomeAssistant, service: str, fields: dict[str, object]) -> None:
    assert await async_setup_component(hass, DOMAIN, {})

    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(DOMAIN, service, fields, blocking=True)

    assert error.value.translation_domain == DOMAIN
    assert error.value.translation_key == "no_managed_target"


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

    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=_MOCK_LOCATION,
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    return entry, entity_ids


async def _call_set_schedule(hass: HomeAssistant, entity_id: str, **kwargs: object) -> None:
    data: dict[str, object] = {"entity_id": [entity_id], **kwargs}
    await hass.services.async_call(DOMAIN, SERVICE_SET_SCHEDULE, data, blocking=True)
    await hass.async_block_till_done()


async def test_set_schedule_save_failure_keeps_previous_override(hass: HomeAssistant) -> None:
    entry, (light_id,) = await _setup_integration(hass, [_make_demo_light("save_error", "Save Error")])
    await _call_set_schedule(hass, light_id, wake_time="06:30")
    controller = entry.runtime_data

    with (
        patch.object(controller._override_store, "async_save", side_effect=OSError("disk full")),
        pytest.raises(HomeAssistantError) as error,
    ):
        await _call_set_schedule(hass, light_id, wake_time="07:00")
    assert error.value.translation_key == "schedule_save_failed"
    assert controller._schedule_override.wake_time == time(6, 30)


@pytest.mark.parametrize("target", ["light", "controller", "sleep_mode"])
async def test_set_wake_time_only(hass: HomeAssistant, target: str) -> None:
    lights = [_make_demo_light("ss_wake_only", "SS Wake Only")] if target == "light" else []
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, lights)

    controller = entry.runtime_data
    assert controller._schedule_override.wake_time is None

    if target == "light":
        entity_id = entity_ids[0]
    else:
        entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        entity_id = next(entity.entity_id for entity in entities if entity.translation_key == target)
    if target == "sleep_mode":
        with pytest.raises(ServiceValidationError) as error:
            await _call_set_schedule(hass, entity_id, wake_time=time(7, 0))
        assert error.value.translation_key == "no_managed_target"
        assert controller._schedule_override.wake_time is None
        return
    await _call_set_schedule(hass, entity_id, wake_time=time(7, 0))

    assert controller._schedule_override.wake_time == time(7, 0)
    assert controller._schedule_override.sleep_time is None


async def test_set_sleep_time_only(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_sleep_only", "SS Sleep Only")])

    controller = entry.runtime_data
    assert controller._schedule_override.sleep_time is None

    await _call_set_schedule(hass, entity_ids[0], sleep_time=time(22, 30))

    assert controller._schedule_override.sleep_time == time(22, 30)
    assert controller._schedule_override.wake_time is None


async def test_set_both_wake_and_sleep_time(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_both", "SS Both")])

    controller = entry.runtime_data

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_SCHEDULE,
        {"entity_id": [entity_ids[0]], "wake_time": time(6, 30), "sleep_time": time(23, 0)},
        blocking=True,
    )

    assert controller._schedule_override.wake_time == time(6, 30)
    assert controller._schedule_override.sleep_time == time(23, 0)


async def test_clear_wake_time_with_null(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_clear_wake", "SS Clear Wake")])

    controller = entry.runtime_data

    await _call_set_schedule(hass, entity_ids[0], wake_time=time(7, 0))
    assert controller._schedule_override.wake_time == time(7, 0)

    await _call_set_schedule(hass, entity_ids[0], wake_time=None)
    assert controller._schedule_override.wake_time is None


async def test_clear_sleep_time_with_null(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_clear_sleep", "SS Clear Sleep")])

    controller = entry.runtime_data

    await _call_set_schedule(hass, entity_ids[0], sleep_time=time(22, 0))
    assert controller._schedule_override.sleep_time == time(22, 0)

    await _call_set_schedule(hass, entity_ids[0], sleep_time=None)
    assert controller._schedule_override.sleep_time is None


async def test_auto_sleep_mode_true(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_asm_true", "SS ASM True")])

    controller = entry.runtime_data
    assert controller._schedule_override.auto_sleep_mode is False

    await _call_set_schedule(hass, entity_ids[0], auto_sleep_mode=True)

    assert controller._schedule_override.auto_sleep_mode is True


async def test_auto_sleep_mode_false(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_asm_false", "SS ASM False")])

    controller = entry.runtime_data

    await _call_set_schedule(hass, entity_ids[0], auto_sleep_mode=True)
    assert controller._schedule_override.auto_sleep_mode is True

    await _call_set_schedule(hass, entity_ids[0], auto_sleep_mode=False)
    assert controller._schedule_override.auto_sleep_mode is False


async def test_auto_sleep_mode_omitted_leaves_unchanged(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_asm_omit", "SS ASM Omit")])

    controller = entry.runtime_data

    await _call_set_schedule(hass, entity_ids[0], auto_sleep_mode=True)
    assert controller._schedule_override.auto_sleep_mode is True

    await _call_set_schedule(hass, entity_ids[0], wake_time=time(8, 0))
    assert controller._schedule_override.auto_sleep_mode is True


async def test_permanent_writes_options(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_perm_opts", "SS Perm Opts")])

    controller = entry.runtime_data
    assert CONF_WAKE_TIME not in entry.options

    await _call_set_schedule(
        hass,
        entity_ids[0],
        wake_time=time(6, 45),
        sleep_time=time(22, 15),
        auto_sleep_mode=True,
        permanent=True,
    )

    assert entry.options[CONF_WAKE_TIME] == time(6, 45)
    assert entry.options[CONF_SLEEP_TIME] == time(22, 15)
    assert entry.options[CONF_AUTO_SLEEP_MODE] is True
    assert controller._schedule_override.wake_time is None
    assert controller._schedule_override.sleep_time is None
    assert controller._schedule_override.auto_sleep_mode is False


async def test_permanent_clears_matching_override(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_perm_clear", "SS Perm Clear")])

    controller = entry.runtime_data

    await _call_set_schedule(hass, entity_ids[0], wake_time=time(7, 0))
    assert controller._schedule_override.wake_time == time(7, 0)

    await _call_set_schedule(hass, entity_ids[0], wake_time=time(8, 30), permanent=True)

    assert controller._schedule_override.wake_time is None
    assert entry.options[CONF_WAKE_TIME] == time(8, 30)


async def test_permanent_clears_existing_value_with_null(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_perm_null", "SS Perm Null")])

    await _call_set_schedule(hass, entity_ids[0], wake_time=time(7, 0), permanent=True)
    assert entry.options[CONF_WAKE_TIME] == time(7, 0)

    await _call_set_schedule(hass, entity_ids[0], wake_time=None, permanent=True)
    assert CONF_WAKE_TIME not in entry.options


async def test_override_persists_across_reload(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(hass, [_make_demo_light("ss_persist", "SS Persist")])

    controller = entry.runtime_data
    await _call_set_schedule(
        hass,
        entity_ids[0],
        wake_time=time(7, 15),
        sleep_time=time(23, 45),
        auto_sleep_mode=True,
    )
    assert controller._schedule_override.wake_time == time(7, 15)

    with (
        patch.object(LightAdapter, "async_apply", AsyncMock()),
        patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            return_value=_MOCK_LOCATION,
        ),
    ):
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    controller_after = entry.runtime_data
    assert controller_after._schedule_override.wake_time == time(7, 15)
    assert controller_after._schedule_override.sleep_time == time(23, 45)
    assert controller_after._schedule_override.auto_sleep_mode is True
