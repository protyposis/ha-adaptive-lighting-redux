from __future__ import annotations

from unittest.mock import AsyncMock, patch

import probatio
import pytest
from astral import Observer
from freezegun import freeze_time
from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.const import (
    ATTR_DOMAIN,
    ATTR_ENTITY_ID,
    ATTR_SERVICE,
    ATTR_SERVICE_DATA,
    EVENT_CALL_SERVICE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import Context, Event, HomeAssistant, State, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockConfigEntry,
    mock_state_change_event,
    setup_test_component_platform,
)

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
    CONF_TURN_ON_TRANSITION,
    CONF_WORKAROUND,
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
    WorkaroundType,
)
from custom_components.adaptive_lighting_redux.context import is_alx_context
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

_LIGHT_1 = "light.room_a"
_LIGHT_2 = "light.room_b"


@pytest.fixture
def entry_two_lights(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Controller",
        data={CONF_CONTROLLER_NAME: "Test Controller"},
        options=_CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Room A",
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: _LIGHT_1},
            },
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Room B",
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: _LIGHT_2},
            },
        ],
    )
    entry.add_to_hass(hass)
    return entry


def _make_light_state(entity_id: str, state: str, brightness: int = 200) -> State:
    return State(
        entity_id,
        state,
        attributes={
            "supported_color_modes": ["color_temp"],
            "brightness": brightness,
            "color_temp_kelvin": 4000,
        },
    )


def _set_light_state(
    hass: HomeAssistant,
    entity_id: str,
    state: str,
    brightness: int = 200,
    old_state_str: str | None = None,
) -> None:
    new = _make_light_state(entity_id, state, brightness)
    old = _make_light_state(entity_id, old_state_str) if old_state_str else None
    hass.states.async_set(entity_id, state, new.attributes)
    mock_state_change_event(hass, new, old)


def _fire_light_turn_on(
    hass: HomeAssistant,
    entity_id: str,
    *,
    brightness: int | None = None,
    transition: int | None = None,
    context: Context | None = None,
) -> None:
    service_data: dict[str, object] = {ATTR_ENTITY_ID: entity_id}
    if brightness is not None:
        service_data["brightness"] = brightness
    if transition is not None:
        service_data["transition"] = transition
    hass.bus.fire(
        EVENT_CALL_SERVICE,
        {
            ATTR_DOMAIN: "light",
            ATTR_SERVICE: SERVICE_TURN_ON,
            ATTR_SERVICE_DATA: service_data,
        },
        context=context,
    )


def _assert_switch_intensity(hass: HomeAssistant, entity_id: str, expected: int) -> None:
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["intensity"] == expected


async def test_light_intensity(hass: HomeAssistant, entry_two_lights: MockConfigEntry) -> None:
    entry = entry_two_lights
    for light_id in (_LIGHT_1, _LIGHT_2):
        hass.states.async_set(light_id, STATE_OFF, _make_light_state(light_id, STATE_OFF).attributes)
    with (
        freeze_time("2026-03-20 12:00:00", real_asyncio=True),
        patch.object(LightAdapter, "async_apply", AsyncMock()) as apply,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        sid = next(s for s, sub in entry.subentries.items() if sub.data.get(CONF_LIGHT_ENTITY_ID) == _LIGHT_1)
        number = er.async_get(hass).async_get_entity_id("number", DOMAIN, f"{sid}_intensity")
        assert number is not None
        assert hass.states.is_state(number, "100")
        switch = er.async_get(hass).async_get_entity_id("switch", DOMAIN, f"{sid}_light")
        assert switch is not None
        _assert_switch_intensity(hass, switch, 100)

        async def set_intensity(value: int) -> None:
            await hass.services.async_call(
                "number", "set_value", {ATTR_ENTITY_ID: number, "value": value}, blocking=True
            )

        await set_intensity(0)
        _assert_switch_intensity(hass, switch, 0)
        apply.assert_not_awaited()
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert hass.states.is_state(number, "0")
        _assert_switch_intensity(hass, switch, 0)
        controller = entry.runtime_data
        assert controller.get_light(_LIGHT_2).intensity == 100
        normal = await controller.async_compute_adaptive_patch(_LIGHT_2)
        assert normal is not None
        kelvin = normal["color_temp_kelvin"]
        assert await controller.async_compute_adaptive_patch(_LIGHT_1) == {
            "brightness": 38,
            "color_temp_kelvin": kelvin,
        }
        _set_light_state(hass, _LIGHT_1, STATE_ON, old_state_str=STATE_OFF)
        await hass.async_block_till_done()
        await controller.async_set_manual_control([_LIGHT_1], False)
        await set_intensity(50)
        await hass.async_block_till_done()
        assert controller.get_light(_LIGHT_1).intensity == 50
        adjusted = await controller.async_compute_adaptive_patch(_LIGHT_1)
        assert adjusted is not None and adjusted["color_temp_kelvin"] == kelvin
        assert apply.await_args is not None
        decision = apply.await_args.args[0]
        assert decision.entity_id == _LIGHT_1
        assert decision.service_data["brightness"] == adjusted["brightness"]
        assert decision.service_data["color_temp_kelvin"] == kelvin
        await controller.set_sleep_mode(_LIGHT_1, True)
        sleep = await controller.async_compute_adaptive_patch(_LIGHT_1)
        assert sleep is not None and sleep["brightness"] == 3
        await set_intensity(25)
        assert await controller.async_compute_adaptive_patch(_LIGHT_1) == sleep
        await controller.async_set_manual_control([_LIGHT_1], True)
        await set_intensity(100)
        assert await controller.async_compute_adaptive_patch(_LIGHT_1) is None


async def test_set_intensity_targets(hass: HomeAssistant, entry_two_lights: MockConfigEntry) -> None:
    entry = entry_two_lights
    registry = er.async_get(hass)
    area = ar.async_get(hass).async_create("Kitchen")
    for light_id in (_LIGHT_1, _LIGHT_2):
        registry.async_get_or_create("light", "test", light_id, suggested_object_id=light_id.split(".")[1])
        hass.states.async_set(light_id, STATE_OFF, _make_light_state(light_id, STATE_OFF).attributes)
    registry.async_update_entity(_LIGHT_1, area_id=area.id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    switch = registry.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_controller")
    assert switch is not None
    numbers: dict[str, str] = {}
    for sid, sub in entry.subentries.items():
        number_id = registry.async_get_entity_id("number", DOMAIN, f"{sid}_intensity")
        assert number_id is not None
        numbers[sub.data[CONF_LIGHT_ENTITY_ID]] = number_id

    async def set_intensity(value: int, **targets: str) -> None:
        await hass.services.async_call(DOMAIN, "set_intensity", {"intensity": value, **targets}, blocking=True)

    await set_intensity(40, area_id=area.id)
    for sid, sub in entry.subentries.items():
        light_switch = registry.async_get_entity_id("switch", DOMAIN, f"{sid}_light")
        assert light_switch is not None
        expected = 40 if sub.data[CONF_LIGHT_ENTITY_ID] == _LIGHT_1 else 100
        _assert_switch_intensity(hass, light_switch, expected)
    assert hass.states.is_state(numbers[_LIGHT_1], "40")
    assert hass.states.is_state(numbers[_LIGHT_2], "100")
    await set_intensity(0, entity_id=_LIGHT_2)
    assert hass.states.is_state(numbers[_LIGHT_2], "0")
    await set_intensity(70, entity_id=switch, area_id=area.id)
    for light_id, number in numbers.items():
        assert hass.states.is_state(number, "70")
        state = hass.states.get(number)
        assert state is not None and state.attributes["max"] == 100
        assert hass.states.is_state(light_id, STATE_OFF)
    with pytest.raises(ServiceValidationError):
        await set_intensity(10, area_id="unknown")
    for value in (-1, 101):
        with pytest.raises(probatio.Invalid):
            await set_intensity(value, entity_id=switch)


async def test_sensor_updates_to_manual_after_brightness_change(
    hass: HomeAssistant,
    entry_two_lights: MockConfigEntry,
) -> None:

    mock_location = Observer(52.0, 4.0)

    with (
        patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", return_value=mock_location),
        patch.object(LightAdapter, "async_apply", AsyncMock()),
    ):
        await hass.config_entries.async_setup(entry_two_lights.entry_id)
        await hass.async_block_till_done()

        subentry_id = next(
            sid for sid, sub in entry_two_lights.subentries.items() if sub.data.get(CONF_LIGHT_ENTITY_ID) == _LIGHT_1
        )
        registry = er.async_get(hass)
        sensor_entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{subentry_id}_al_status")
        switch_entity_id = registry.async_get_entity_id("switch", DOMAIN, f"{subentry_id}_light")
        assert sensor_entity_id is not None
        assert switch_entity_id is not None

        _set_light_state(hass, _LIGHT_1, STATE_ON, old_state_str="off")
        await hass.async_block_till_done()

        state = hass.states.get(sensor_entity_id)
        assert state is not None
        assert state.state == "adapting_all"

        await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: switch_entity_id}, blocking=True)
        await hass.async_block_till_done()

        state = hass.states.get(sensor_entity_id)
        assert state is not None
        assert state.state == "disabled"

        await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: switch_entity_id}, blocking=True)
        await hass.async_block_till_done()

        state = hass.states.get(sensor_entity_id)
        assert state is not None
        assert state.state == "adapting_all"

        _set_light_state(hass, _LIGHT_1, STATE_ON, brightness=128, old_state_str=STATE_ON)
        _fire_light_turn_on(hass, _LIGHT_1, brightness=128)
        await hass.async_block_till_done()

        state = hass.states.get(sensor_entity_id)
        assert state is not None
        assert state.state == "adapting_color"

        _set_light_state(hass, _LIGHT_1, STATE_OFF, old_state_str=STATE_ON)
        await hass.async_block_till_done()

        state = hass.states.get(sensor_entity_id)
        assert state is not None
        assert state.state == "idle"


async def test_interceptor_clamps_adaptive_color_temp_on_turn_on(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    bulb = DemoLight(
        unique_id="demo_ct_bulb",
        device_name="Demo CT Bulb",
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )
    setup_test_component_platform(hass, "light", [bulb])
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entry_ref = registry.async_get_entity_id("light", "test", "demo_ct_bulb")
    assert entry_ref is not None, "DemoLight entity must be registered"
    light_entity_id = entry_ref

    al_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Demo Controller",
        data={CONF_CONTROLLER_NAME: "Demo Controller"},
        options={
            **_CONTROLLER_OPTIONS,
            CONF_MIN_COLOR_TEMP: 1800,
            CONF_MAX_COLOR_TEMP: 1810,
            CONF_TURN_ON_TRANSITION: 0.5,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Demo CT Bulb",
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: light_entity_id},
            },
        ],
    )
    al_entry.add_to_hass(hass)

    mock_location = Observer(52.0, 4.0)

    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=mock_location,
    ):
        await hass.config_entries.async_setup(al_entry.entry_id)
        await hass.async_block_till_done()

        with caplog.at_level("DEBUG", logger="custom_components.adaptive_lighting_redux.interceptor"):
            await hass.services.async_call(
                "light",
                SERVICE_TURN_ON,
                {ATTR_ENTITY_ID: light_entity_id},
                blocking=True,
            )
            await hass.async_block_till_done()

    assert f"rewriting turn-on for {light_entity_id} (single-target was_off=True patch=" in caplog.text
    assert "transition=0.5 source=configured" in caplog.text
    state = hass.states.get(light_entity_id)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes["color_temp_kelvin"] == bulb.min_color_temp_kelvin
    light = al_entry.runtime_data.get_light(light_entity_id)
    assert light is not None
    assert light.last_applied_attrs is not None
    assert light.last_applied_attrs["color_temp_kelvin"] == bulb.min_color_temp_kelvin
    assert not light.manual.color_manual


async def test_interceptor_respects_explicit_brightness_on_turn_on(
    hass: HomeAssistant,
) -> None:
    bulb = DemoLight(
        unique_id="demo_ct_bulb_explicit",
        device_name="Demo CT Bulb Explicit",
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )
    setup_test_component_platform(hass, "light", [bulb])
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entry_ref = registry.async_get_entity_id("light", "test", "demo_ct_bulb_explicit")
    assert entry_ref is not None
    light_entity_id = entry_ref

    al_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Demo Controller",
        data={CONF_CONTROLLER_NAME: "Demo Controller"},
        options={**_CONTROLLER_OPTIONS, CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL},
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Demo CT Bulb Explicit",
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: light_entity_id},
            },
        ],
    )
    al_entry.add_to_hass(hass)

    mock_location = Observer(52.0, 4.0)

    requested_brightness = 77

    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=mock_location,
    ):
        await hass.config_entries.async_setup(al_entry.entry_id)
        await hass.async_block_till_done()

        await hass.services.async_call(
            "light",
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: light_entity_id, "brightness": requested_brightness},
            blocking=True,
        )
        await hass.async_block_till_done()

    state = hass.states.get(light_entity_id)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes.get("brightness") == requested_brightness, (
        "Interceptor must not overwrite explicit brightness with adaptive value"
    )

    controller = al_entry.runtime_data
    light = controller.get_light(light_entity_id)
    assert light is not None
    assert light.manual.brightness_manual is True, "Explicit brightness on turn-on must mark brightness as manual"
    assert light.manual.color_manual is False, "Color must not be marked manual when only brightness was specified"


async def test_tradfri_turn_on_with_transition_emits_two_calls(
    hass: HomeAssistant,
) -> None:
    bulb = DemoLight(
        unique_id="demo_tradfri_bulb",
        device_name="Demo Tradfri Bulb",
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )
    setup_test_component_platform(hass, "light", [bulb])
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entry_ref = registry.async_get_entity_id("light", "test", "demo_tradfri_bulb")
    assert entry_ref is not None
    light_entity_id = entry_ref

    al_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Tradfri Controller",
        data={CONF_CONTROLLER_NAME: "Tradfri Controller"},
        options=_CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Demo Tradfri Bulb",
                "unique_id": None,
                "data": {
                    CONF_LIGHT_ENTITY_ID: light_entity_id,
                    CONF_WORKAROUND: WorkaroundType.TRADFRI.value,
                },
            },
        ],
    )
    al_entry.add_to_hass(hass)

    mock_location = Observer(52.0, 4.0)

    captured: list[dict[str, object]] = []

    @callback
    def _capture(event: Event) -> None:
        data = event.data
        if data.get(ATTR_DOMAIN) != "light" or data.get(ATTR_SERVICE) != SERVICE_TURN_ON:
            return
        ctx_id = event.context.id if event.context is not None else ""
        if not is_alx_context(hass, ctx_id):
            return
        captured.append(dict(data.get(ATTR_SERVICE_DATA, {})))

    hass.bus.async_listen(EVENT_CALL_SERVICE, _capture)

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            return_value=mock_location,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds._helpers._async_sleep",
            return_value=None,
        ),
    ):
        await hass.config_entries.async_setup(al_entry.entry_id)
        await hass.async_block_till_done()

        await hass.services.async_call(
            "light",
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: light_entity_id, "transition": 10},
            blocking=True,
        )
        await hass.async_block_till_done()

    assert len(captured) == 2, f"Expected 2 AL-context turn_on calls, got {len(captured)}: {captured}"

    first, second = captured

    assert "brightness" in first
    assert first.get("brightness") != 1
    assert first.get("transition") == 5
    assert "color_temp_kelvin" not in first

    assert "color_temp_kelvin" in second
    assert "brightness" not in second
    assert second.get("transition") == 5


async def _setup_demo_ct_light_with_al(
    hass: HomeAssistant, *, unique_id: str, device_name: str
) -> tuple[str, MockConfigEntry]:
    bulb = DemoLight(
        unique_id=unique_id,
        device_name=device_name,
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )
    setup_test_component_platform(hass, "light", [bulb])
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entry_ref = registry.async_get_entity_id("light", "test", unique_id)
    assert entry_ref is not None
    light_entity_id = entry_ref

    al_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Demo Controller",
        data={CONF_CONTROLLER_NAME: "Demo Controller"},
        options={**_CONTROLLER_OPTIONS, CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL},
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": device_name,
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: light_entity_id},
            },
        ],
    )
    al_entry.add_to_hass(hass)

    mock_location = Observer(52.0, 4.0)

    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=mock_location,
    ):
        await hass.config_entries.async_setup(al_entry.entry_id)
        await hass.async_block_till_done()

    return light_entity_id, al_entry


def _fire_external_state_change(
    hass: HomeAssistant,
    entity_id: str,
    *,
    new_attributes: dict[str, object],
) -> None:
    new_attrs = {"supported_color_modes": ["color_temp"], **new_attributes}
    hass.states.async_set(entity_id, STATE_ON, new_attrs, context=Context())


@pytest.mark.parametrize("brightness", [None, 128])
async def test_intercepted_turn_on_keeps_adapting_while_color_settles(
    hass: HomeAssistant, brightness: int | None
) -> None:
    entity_id, al_entry = await _setup_demo_ct_light_with_al(
        hass, unique_id="demo_settling_color", device_name="Demo Settling Color"
    )
    light = al_entry.runtime_data.get_light(entity_id)
    assert light is not None
    target = {ATTR_ENTITY_ID: entity_id}

    await hass.services.async_call("light", SERVICE_TURN_ON, target, blocking=True)
    await hass.services.async_call("light", SERVICE_TURN_ON, {**target, "color_temp_kelvin": 3000}, blocking=True)
    assert light.manual.color_manual
    await hass.services.async_call("light", SERVICE_TURN_OFF, target, blocking=True)
    await hass.async_block_till_done()
    assert not light.manual.color_manual

    original_turn_on = DemoLight.async_turn_on

    async def report_intermediate_color(bulb: DemoLight, **kwargs: object) -> None:
        kelvin = kwargs["color_temp_kelvin"]
        assert isinstance(kelvin, int)
        await original_turn_on(bulb, **{**kwargs, "color_temp_kelvin": kelvin - 200})

    turn_on_data = target if brightness is None else {**target, "brightness": brightness}
    with patch.object(DemoLight, "async_turn_on", report_intermediate_color):
        await hass.services.async_call("light", SERVICE_TURN_ON, turn_on_data, blocking=True)
        await hass.async_block_till_done()

    assert light.manual.brightness_manual is (brightness is not None)
    assert not light.manual.color_manual


async def test_external_turn_on_no_attrs_marks_no_manual_flags(
    hass: HomeAssistant,
) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        light_entity_id, al_entry = await _setup_demo_ct_light_with_al(
            hass, unique_id="demo_ext_no_attrs", device_name="Demo Ext No Attrs"
        )

        controller = al_entry.runtime_data
        light = controller.get_light(light_entity_id)
        assert light is not None
        light.record_applied({"brightness": 200, "color_temp_kelvin": 4000})

        _fire_external_state_change(
            hass,
            light_entity_id,
            new_attributes={"brightness": 200, "color_temp_kelvin": 4000, "color_mode": "color_temp"},
        )
        await hass.async_block_till_done()

        assert light.manual.brightness_manual is False
        assert light.manual.color_manual is False


async def test_external_turn_on_does_not_refresh_when_disabled(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    light_entity_id, al_entry = await _setup_demo_ct_light_with_al(
        hass, unique_id="demo_ext_disabled", device_name="Demo Ext Disabled"
    )
    switch_id = er.async_get(hass).async_get_entity_id("switch", DOMAIN, f"{al_entry.entry_id}_controller")
    assert switch_id is not None
    await hass.services.async_call("switch", "turn_off", {ATTR_ENTITY_ID: switch_id}, blocking=True)
    await hass.async_block_till_done()

    caplog.clear()
    with (
        caplog.at_level("DEBUG", logger="custom_components.adaptive_lighting_redux.controller"),
        patch.object(al_entry.runtime_data, "async_refresh", new_callable=AsyncMock) as refresh,
    ):
        _fire_external_state_change(hass, light_entity_id, new_attributes={"brightness": 200})
        await hass.async_block_till_done()

    refresh.assert_not_called()
    assert f"external turn-on: {light_entity_id}" not in caplog.text


async def test_external_turn_on_with_user_brightness_marks_brightness_manual_only(
    hass: HomeAssistant,
) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        light_entity_id, al_entry = await _setup_demo_ct_light_with_al(
            hass, unique_id="demo_ext_user_bright", device_name="Demo Ext User Bright"
        )

        controller = al_entry.runtime_data
        light = controller.get_light(light_entity_id)
        assert light is not None
        light.record_applied({"brightness": 200, "color_temp_kelvin": 4000})

        _fire_external_state_change(
            hass,
            light_entity_id,
            new_attributes={"brightness": 50, "color_temp_kelvin": 4000, "color_mode": "color_temp"},
        )
        await hass.async_block_till_done()

        assert light.manual.brightness_manual is True
        assert light.manual.color_manual is False


async def test_external_turn_on_with_user_color_marks_color_manual_only(
    hass: HomeAssistant,
) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        light_entity_id, al_entry = await _setup_demo_ct_light_with_al(
            hass, unique_id="demo_ext_user_color", device_name="Demo Ext User Color"
        )

        controller = al_entry.runtime_data
        light = controller.get_light(light_entity_id)
        assert light is not None
        light.record_applied({"brightness": 200, "color_temp_kelvin": 4000})

        _fire_external_state_change(
            hass,
            light_entity_id,
            new_attributes={"brightness": 200, "hs_color": [120.0, 80.0], "color_mode": "hs"},
        )
        await hass.async_block_till_done()

        assert light.manual.brightness_manual is False
        assert light.manual.color_manual is True


async def test_external_turn_on_with_cold_cache_marks_no_manual_flags(
    hass: HomeAssistant,
) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        light_entity_id, al_entry = await _setup_demo_ct_light_with_al(
            hass, unique_id="demo_ext_cold_cache", device_name="Demo Ext Cold Cache"
        )

        controller = al_entry.runtime_data
        light = controller.get_light(light_entity_id)
        assert light is not None
        assert light.last_applied_attrs is None

        _fire_external_state_change(
            hass,
            light_entity_id,
            new_attributes={"brightness": 50, "color_temp_kelvin": 2000, "color_mode": "color_temp"},
        )
        await hass.async_block_till_done()

        assert light.manual.brightness_manual is False
        assert light.manual.color_manual is False
