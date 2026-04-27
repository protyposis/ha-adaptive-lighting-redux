from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import (
    ATTR_DOMAIN,
    ATTR_ENTITY_ID,
    ATTR_SERVICE,
    ATTR_SERVICE_DATA,
    EVENT_CALL_SERVICE,
    SERVICE_TURN_ON,
    STATE_ON,
)
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_state_change_event,
)

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_PROFILE_NAME,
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
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    BrightnessMode,
)

_PROFILE_OPTIONS = {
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

_LIGHT_1 = "light.room_a"
_LIGHT_2 = "light.room_b"


@pytest.fixture
def entry_two_lights(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Profile",
        data={CONF_PROFILE_NAME: "Test Profile"},
        options=_PROFILE_OPTIONS,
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
    context: Context | None = None,
) -> None:
    service_data: dict[str, object] = {ATTR_ENTITY_ID: entity_id}
    if brightness is not None:
        service_data["brightness"] = brightness
    hass.bus.fire(
        EVENT_CALL_SERVICE,
        {
            ATTR_DOMAIN: "light",
            ATTR_SERVICE: SERVICE_TURN_ON,
            ATTR_SERVICE_DATA: service_data,
        },
        context=context,
    )


async def test_sensor_updates_to_manual_after_brightness_change(
    hass: HomeAssistant,
    entry_two_lights: MockConfigEntry,
) -> None:
    from custom_components.adaptive_lighting_redux.light_controller import LightController

    with (
        patch("homeassistant.helpers.sun.get_astral_location"),
        patch.object(LightController, "async_apply", AsyncMock()),
    ):
        await hass.config_entries.async_setup(entry_two_lights.entry_id)
        await hass.async_block_till_done()

        subentry_id = next(
            sid for sid, sub in entry_two_lights.subentries.items() if sub.data.get(CONF_LIGHT_ENTITY_ID) == _LIGHT_1
        )
        registry = er.async_get(hass)
        sensor_entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{subentry_id}_al_status")
        assert sensor_entity_id is not None

        _set_light_state(hass, _LIGHT_1, STATE_ON, old_state_str="off")
        await hass.async_block_till_done()

        state = hass.states.get(sensor_entity_id)
        assert state is not None
        assert state.state == "adapting"

        _set_light_state(hass, _LIGHT_1, STATE_ON, brightness=128, old_state_str=STATE_ON)
        _fire_light_turn_on(hass, _LIGHT_1, brightness=128)
        await hass.async_block_till_done()

        state = hass.states.get(sensor_entity_id)
        assert state is not None
        assert state.state == "manual_color_only"


async def test_interceptor_injects_adaptive_values_on_turn_on(
    hass: HomeAssistant,
    entry_two_lights: MockConfigEntry,
) -> None:
    received_calls: list[dict[str, object]] = []

    async def _fake_turn_on(call: object) -> None:
        from homeassistant.core import ServiceCall

        assert isinstance(call, ServiceCall)
        received_calls.append(dict(call.data))

    hass.services.async_register("light", SERVICE_TURN_ON, _fake_turn_on)
    hass.services.async_register("light", "toggle", _fake_turn_on)

    mock_location = MagicMock()
    mock_location.observer.latitude = 52.0
    mock_location.observer.longitude = 4.0
    mock_location.timezone = "UTC"

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(mock_location, 0),
    ):
        await hass.config_entries.async_setup(entry_two_lights.entry_id)
        await hass.async_block_till_done()

        hass.states.async_set(
            _LIGHT_1,
            "off",
            {"supported_color_modes": ["color_temp"], "brightness": 200, "color_temp_kelvin": 4000},
        )
        await hass.async_block_till_done()

        await hass.services.async_call(
            "light",
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: _LIGHT_1},
            blocking=True,
        )
        await hass.async_block_till_done()

    assert received_calls, "light.turn_on should have been called"
    call_data = received_calls[-1]
    params: dict[str, object] = call_data.get("params", call_data)  # type: ignore[assignment]
    assert "brightness" in params, f"Interceptor should inject brightness, got: {call_data}"
    assert "color_temp_kelvin" in params, f"Interceptor should inject color_temp_kelvin, got: {call_data}"
    assert params.get("transition") == 0, f"Interceptor should set transition=0, got: {call_data}"
