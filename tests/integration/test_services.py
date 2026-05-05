from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, setup_test_component_platform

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
    CONF_SUNRISE_OFFSET,
    CONF_SUNSET_OFFSET,
    CONF_TRANSITION,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_SUNRISE_OFFSET,
    DEFAULT_SUNSET_OFFSET,
    DEFAULT_TRANSITION,
    DOMAIN,
    SERVICE_APPLY,
    SERVICE_SET_MANUAL_CONTROL,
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
    CONF_SUNRISE_OFFSET: DEFAULT_SUNRISE_OFFSET,
    CONF_SUNSET_OFFSET: DEFAULT_SUNSET_OFFSET,
    CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
    CONF_TRANSITION: DEFAULT_TRANSITION,
    CONF_INTERVAL: DEFAULT_INTERVAL,
    CONF_ADAPT_MODE: AdaptMode.ADAPT_UNSPECIFIED,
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
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(_MOCK_LOCATION, 0),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    return entry, entity_ids


async def test_apply_all_lights_no_entity_id(hass: HomeAssistant) -> None:
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with patch.object(LightController, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("svc_apply_1", "Service Apply 1")],
        )

    refresh_mock = AsyncMock()
    entry.runtime_data.async_refresh = refresh_mock  # type: ignore[method-assign]

    await hass.services.async_call(DOMAIN, SERVICE_APPLY, {}, blocking=True)
    await hass.async_block_till_done()

    refresh_mock.assert_awaited_once_with()


async def test_apply_specific_entity_id(hass: HomeAssistant) -> None:
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with patch.object(LightController, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [
                _make_demo_light("svc_apply_a", "Service Apply A"),
                _make_demo_light("svc_apply_b", "Service Apply B"),
            ],
        )

    refresh_mock = AsyncMock()
    entry.runtime_data.async_refresh = refresh_mock  # type: ignore[method-assign]

    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {ATTR_ENTITY_ID: [entity_ids[0]]},
        blocking=True,
    )
    await hass.async_block_till_done()

    refresh_mock.assert_awaited_once()
    called_ids = refresh_mock.call_args[0][0]
    assert entity_ids[0] in called_ids
    assert entity_ids[1] not in called_ids


async def test_apply_unknown_entity_id_is_silently_ignored(hass: HomeAssistant) -> None:
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with patch.object(LightController, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("svc_apply_unknown", "Service Apply Unknown")],
        )

    refresh_mock = AsyncMock()
    entry.runtime_data.async_refresh = refresh_mock  # type: ignore[method-assign]

    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {ATTR_ENTITY_ID: ["light.does_not_exist"]},
        blocking=True,
    )
    await hass.async_block_till_done()

    refresh_mock.assert_not_awaited()


async def test_apply_triggers_light_controller_for_on_light(hass: HomeAssistant) -> None:
    _, entity_ids = await _setup_integration(
        hass,
        [_make_demo_light("svc_apply_on", "Service Apply On")],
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

    from custom_components.adaptive_lighting_redux.light_controller import LightController

    apply_mock = AsyncMock()
    with (
        patch.object(LightController, "async_apply", apply_mock),
        patch(
            "homeassistant.helpers.sun.get_astral_location",
            return_value=(_MOCK_LOCATION, 0),
        ),
    ):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_APPLY,
            {ATTR_ENTITY_ID: [light_entity_id]},
            blocking=True,
        )
        await hass.async_block_till_done()

    assert apply_mock.await_count >= 1


async def test_set_manual_control_true_marks_light_manual(hass: HomeAssistant) -> None:
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with patch.object(LightController, "async_apply", AsyncMock()):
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
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with patch.object(LightController, "async_apply", AsyncMock()):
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


async def test_set_manual_control_unknown_entity_is_ignored(hass: HomeAssistant) -> None:
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with patch.object(LightController, "async_apply", AsyncMock()):
        await _setup_integration(
            hass,
            [_make_demo_light("svc_mc_unk", "Service MC Unknown")],
        )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: ["light.not_managed"], "manual_control": True},
        blocking=True,
    )
    await hass.async_block_till_done()


async def test_set_manual_control_two_lights_independent(hass: HomeAssistant) -> None:
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with patch.object(LightController, "async_apply", AsyncMock()):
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
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with patch.object(LightController, "async_apply", AsyncMock()):
        await _setup_integration(
            hass,
            [_make_demo_light("svc_reg", "Service Reg")],
        )

    assert hass.services.has_service(DOMAIN, SERVICE_APPLY)
    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)


async def test_services_removed_after_unload(hass: HomeAssistant) -> None:
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with patch.object(LightController, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("svc_unreg", "Service Unreg")],
        )

    assert hass.services.has_service(DOMAIN, SERVICE_APPLY)

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert not hass.services.has_service(DOMAIN, SERVICE_APPLY)
    assert not hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)
