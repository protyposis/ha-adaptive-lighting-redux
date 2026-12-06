from __future__ import annotations

import asyncio
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch

import homeassistant.helpers.entity_registry as er_mod
import pytest

from custom_components.adaptive_lighting_redux.light_workarounds import TradfriWorkaround, TradfriZ2MWorkaround
from custom_components.adaptive_lighting_redux.light_workarounds._mqtt_json_light_capture import (
    MqttPublishCommand,
)
from custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m import (
    _NO_COLOR_EXECUTE_IF_OFF_MODEL_CODES,
    _is_color_execute_if_off_confirmed,
)

from .helpers import make_hass, make_mock_registries


@pytest.fixture
def no_split_sleep() -> Iterator[None]:
    with patch(
        "custom_components.adaptive_lighting_redux.light_workarounds._helpers._async_sleep",
        return_value=None,
    ):
        yield


def _make_registry_with_sensor(light_entity_id: str, sensor_entity_id: str, device_id: str = "device_1") -> MagicMock:
    light_entry = MagicMock()
    light_entry.device_id = device_id
    light_entry.entity_id = light_entity_id

    sensor_entry = MagicMock()
    sensor_entry.device_id = device_id
    sensor_entry.entity_id = sensor_entity_id

    other_entry = MagicMock()
    other_entry.device_id = "other_device"
    other_entry.entity_id = "sensor.other_color_options"

    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=light_entry)
    entity_registry.entities = MagicMock()
    entity_registry.entities.values = MagicMock(return_value=[light_entry, sensor_entry, other_entry])
    return entity_registry


def _make_registry_without_sensor(light_entity_id: str, device_id: str = "device_1") -> MagicMock:
    light_entry = MagicMock()
    light_entry.device_id = device_id
    light_entry.entity_id = light_entity_id

    other_entry = MagicMock()
    other_entry.device_id = "other_device"
    other_entry.entity_id = "sensor.other_color_options"

    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=light_entry)
    entity_registry.entities = MagicMock()
    entity_registry.entities.values = MagicMock(return_value=[light_entry, other_entry])
    return entity_registry


def _make_registry_without_entity() -> MagicMock:
    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=None)
    entity_registry.entities = MagicMock()
    entity_registry.entities.values = MagicMock(return_value=[])
    return entity_registry


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_splits_brightness_and_color() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=50)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await plugin.async_apply_refresh(
            hass,
            "light.ikea",
            {"brightness": 180, "color_temp_kelvin": 4000, "transition": 1},
        )
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    first_data = calls[0][0][2]
    assert "brightness" in first_data
    assert "color_temp_kelvin" not in first_data
    assert first_data["transition"] == pytest.approx(0.5)
    second_data = calls[1][0][2]
    assert "color_temp_kelvin" in second_data
    assert "brightness" not in second_data
    assert second_data["transition"] == pytest.approx(0.5)
    mock_sleep.assert_called_once_with(pytest.approx(0.55))


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_no_split_when_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(hass, "light.ikea", {"brightness": 180})
    hass.services.async_call.assert_called_once()


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_no_split_when_only_color() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(hass, "light.ikea", {"color_temp_kelvin": 4000})
    hass.services.async_call.assert_called_once()


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_collapses_when_transition_zero() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
        )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.ikea", "brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
        blocking=False,
    )
    mock_sleep.assert_not_called()


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_no_optimization_when_no_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 1
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data["color_temp_kelvin"] == 4000
    assert data["transition"] == 10


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_single_call_when_transition_and_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "transition": 10},
    )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.ikea", "brightness": 200, "transition": 10},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_preserves_total_wall_time() -> None:
    for t in [0.5, 1, 2, 4.9, 10]:
        hass = make_hass()
        plugin = TradfriZ2MWorkaround(split_delay_ms=50)
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await plugin.async_apply_refresh(
                hass,
                "light.ikea",
                {"brightness": 180, "color_temp_kelvin": 4000, "transition": t},
            )
        calls = hass.services.async_call.call_args_list
        assert calls[0][0][2]["transition"] == pytest.approx(t / 2), f"T={t}: first half wrong"
        assert calls[1][0][2]["transition"] == pytest.approx(t / 2), f"T={t}: second half wrong"
        mock_sleep.assert_called_once_with(pytest.approx(t / 2 + 0.05))


@pytest.mark.asyncio
async def test_tradfri_z2m_split_delay_is_applied() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=10)
    await plugin.async_apply_refresh(
        hass,
        "light.ikea",
        {"brightness": 180, "color_temp_kelvin": 4000, "transition": 1},
    )
    assert hass.services.async_call.call_count == 2


@pytest.mark.asyncio
async def test_execute_if_off_already_true() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = '{"color_options": {"execute_if_off": true}}'
    hass.states.get.return_value = state
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is True


@pytest.mark.asyncio
async def test_execute_if_off_yaml_style_true() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = "{'execute_if_off': True}"
    hass.states.get.return_value = state
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is True


@pytest.mark.asyncio
async def test_execute_if_off_flat_dict() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = '{"execute_if_off": true}'
    hass.states.get.return_value = state
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is True


@pytest.mark.asyncio
async def test_execute_if_off_yaml_style_false() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = "{'execute_if_off': False}"
    hass.states.get.return_value = state
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_explicit_false() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = '{"color_options": {"execute_if_off": false}}'
    hass.states.get.return_value = state
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_missing_sensor() -> None:
    hass = make_hass()
    hass.states.get.return_value = None
    entity_registry = _make_registry_without_sensor("light.living_room")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_unknown_state() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = "unknown"
    hass.states.get.return_value = state
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_unavailable_state() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = "unavailable"
    hass.states.get.return_value = state
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_malformed_json() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = "not json"
    hass.states.get.return_value = state
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_missing_key() -> None:
    hass = make_hass()

    state1 = MagicMock()
    state1.state = '{"other_key": true}'
    hass.states.get.return_value = state1
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is False

    state2 = MagicMock()
    state2.state = '{"color_options": {}}'
    hass.states.get.return_value = state2
    entity_registry = _make_registry_with_sensor("light.living_room", "sensor.living_room_color_options")
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_no_device_id() -> None:
    hass = make_hass()
    light_entry = MagicMock()
    light_entry.device_id = None
    light_entry.entity_id = "light.living_room"
    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=light_entry)
    entity_registry.entities = MagicMock()
    entity_registry.entities.values = MagicMock(return_value=[light_entry])
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_find_color_options_sensor_after_rename() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = '{"color_options": {"execute_if_off": true}}'
    hass.states.get.return_value = state

    light_entry = MagicMock()
    light_entry.device_id = "device_1"
    light_entry.entity_id = "light.new_name"

    sensor_entry = MagicMock()
    sensor_entry.device_id = "device_1"
    sensor_entry.entity_id = "sensor.old_name_color_options"

    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=light_entry)
    entity_registry.entities = MagicMock()
    entity_registry.entities.values = MagicMock(return_value=[light_entry, sensor_entry])

    with patch.object(er_mod, "async_get", return_value=entity_registry):
        assert _is_color_execute_if_off_confirmed(hass, "light.new_name") is True


@pytest.mark.asyncio
async def test_optimized_path_when_execute_if_off_confirmed() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    mqtt_cmd = MqttPublishCommand(
        topic="zigbee2mqtt/light_ikea/set",
        payload='{"color_temp": 4000}',
        qos=0,
        retain=False,
    )

    with (
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_color_execute_if_off_confirmed",
            return_value=True,
        ),
    ):
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )

    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list

    assert calls[0][0][0] == "mqtt"
    assert calls[0][0][1] == "publish"
    mqtt_data = calls[0][0][2]
    assert mqtt_data["topic"] == mqtt_cmd.topic
    assert mqtt_data["payload"] == mqtt_cmd.payload
    assert mqtt_data["qos"] == mqtt_cmd.qos
    assert mqtt_data["retain"] == mqtt_cmd.retain

    assert calls[1][0][0] == "light"
    assert calls[1][0][1] == "turn_on"
    light_data = calls[1][0][2]
    assert light_data["entity_id"] == "light.ikea"
    assert light_data["brightness"] == 200
    assert light_data["transition"] == 10
    assert "color_temp_kelvin" not in light_data


@pytest.mark.asyncio
async def test_optimized_path_does_not_call_super() -> None:
    """The optimized path replaces (not extends) the base class split behavior.

    Calling super().async_apply_initial in the optimized path would cause
    double commands: the optimized MQTT+brightness AND the base class
    split brightness + color sequence. This test guards against that regression.
    """
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    mqtt_cmd = MqttPublishCommand(
        topic="zigbee2mqtt/light_ikea/set",
        payload='{"color_temp": 4000}',
        qos=0,
        retain=False,
    )

    with (
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_color_execute_if_off_confirmed",
            return_value=True,
        ),
        patch.object(
            TradfriWorkaround,
            "async_apply_initial",
            new_callable=AsyncMock,
        ) as mock_super,
    ):
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )

    mock_super.assert_not_called()
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][0] == "mqtt"
    assert calls[1][0][0] == "light"


@pytest.mark.asyncio
async def test_fallback_when_not_confirmed_immediately(
    no_split_sleep: None,
) -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    mqtt_cmd = MqttPublishCommand(
        topic="zigbee2mqtt/light_ikea/set",
        payload='{"color_temp": 4000}',
        qos=0,
        retain=False,
    )

    with (
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_color_execute_if_off_confirmed",
            return_value=False,
        ),
    ):
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )

    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list

    assert calls[0][0][0] == "light"
    assert calls[0][0][1] == "turn_on"
    light_data = calls[0][0][2]
    assert light_data["brightness"] == 200
    assert light_data["transition"] == 5
    assert "color_temp_kelvin" not in light_data

    assert calls[1][0][0] == "light"
    assert calls[1][0][1] == "turn_on"
    light_data = calls[1][0][2]
    assert light_data["color_temp_kelvin"] == 4000
    assert light_data["transition"] == 5
    assert "brightness" not in light_data


@pytest.mark.asyncio
@pytest.mark.parametrize("mqtt_error", [None, RuntimeError("MQTT command unavailable")])
async def test_fallback_when_color_command_cannot_be_built(
    no_split_sleep: None, mqtt_error: RuntimeError | None
) -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)

    with (
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=None,
            side_effect=mqtt_error,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_color_execute_if_off_confirmed",
            return_value=True,
        ),
    ):
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )

    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][0] == "light"
    assert calls[1][0][0] == "light"


@pytest.mark.asyncio
async def test_fallback_when_publish_raises(
    no_split_sleep: None,
) -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    mqtt_cmd = MqttPublishCommand(
        topic="zigbee2mqtt/light_ikea/set",
        payload='{"color_temp": 4000}',
        qos=0,
        retain=False,
    )

    call_count = 0

    async def _raising_call(
        domain: str, service: str, service_data: dict[str, object] | None = None, *, blocking: bool = False
    ) -> None:
        nonlocal call_count
        call_count += 1
        if domain == "mqtt":
            raise RuntimeError("MQTT publish failed")
        return None

    hass.services.async_call = _raising_call

    with (
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_color_execute_if_off_confirmed",
            return_value=True,
        ),
    ):
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )

    assert call_count == 3


@pytest.mark.asyncio
async def test_no_optimization_when_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "transition": 10},
    )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.ikea", "brightness": 200, "transition": 10},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_no_optimization_when_only_color() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"color_temp_kelvin": 4000, "transition": 10},
    )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.ikea", "color_temp_kelvin": 4000, "transition": 10},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_no_optimization_when_transition_zero() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
        )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.ikea", "brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
        blocking=False,
    )
    mock_sleep.assert_not_called()


@pytest.mark.asyncio
async def test_cancelled_error_propagates() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)

    with (
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            side_effect=asyncio.CancelledError,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_color_execute_if_off_confirmed",
            return_value=True,
        ),
        pytest.raises(asyncio.CancelledError),
    ):
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )


@pytest.mark.parametrize(
    "model_code",
    list(_NO_COLOR_EXECUTE_IF_OFF_MODEL_CODES),
)
@pytest.mark.asyncio
async def test_no_color_execute_if_off_model_skips_execute_if_off_optimization(
    model_code: str,
    no_split_sleep: None,
) -> None:
    """Models known to lack color execute_if_off fall back to the split turn-on path."""
    mock_er, mock_dr = make_mock_registries("IKEA of Sweden", f"TRADFRI bulb {model_code.upper()}")
    hass = make_hass()

    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_color_execute_if_off_confirmed",
            return_value=True,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
        ) as mock_build_mqtt,
    ):
        plugin = TradfriZ2MWorkaround(split_delay_ms=0, hass=hass, entity_id="light.ikea_no_exec")
        await plugin.async_apply_initial(
            hass,
            "light.ikea_no_exec",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )

    mock_build_mqtt.assert_not_awaited()
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][0] == "light"
    assert calls[0][0][1] == "turn_on"
    assert calls[1][0][0] == "light"
    assert calls[1][0][1] == "turn_on"


@pytest.mark.parametrize(
    "model_code",
    list(_NO_COLOR_EXECUTE_IF_OFF_MODEL_CODES),
)
@pytest.mark.asyncio
async def test_no_color_execute_if_off_model_uses_z2m_split_refresh(model_code: str) -> None:
    """Models known to lack color execute_if_off keep the smoother Z2M split refresh."""
    mock_er, mock_dr = make_mock_registries("IKEA of Sweden", f"TRADFRI bulb {model_code.upper()}")
    hass = make_hass()

    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
    ):
        plugin = TradfriZ2MWorkaround(split_delay_ms=50, hass=hass, entity_id="light.ikea_no_exec")
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await plugin.async_apply_refresh(
                hass,
                "light.ikea_no_exec",
                {"brightness": 200, "color_temp_kelvin": 4000, "transition": 1},
            )

    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    first_data = calls[0][0][2]
    second_data = calls[1][0][2]
    assert first_data["transition"] == pytest.approx(0.5)
    assert "brightness" in first_data
    assert "color_temp_kelvin" not in first_data
    assert second_data["transition"] == pytest.approx(0.5)
    assert "color_temp_kelvin" in second_data
    assert "brightness" not in second_data
    mock_sleep.assert_called_once_with(pytest.approx(0.55))


@pytest.mark.asyncio
async def test_color_execute_if_off_supported_model_uses_optimization_when_confirmed() -> None:
    """A model that supports color execute_if_off still takes the optimized path."""
    mock_er, mock_dr = make_mock_registries("IKEA of Sweden", "TRADFRI bulb E27 WS opal 1000lm")
    hass = make_hass()
    mqtt_cmd = MqttPublishCommand(
        topic="zigbee2mqtt/light_ikea/set",
        payload='{"color_temp": 4000}',
        qos=0,
        retain=False,
    )

    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_color_execute_if_off_confirmed",
            return_value=True,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
    ):
        plugin = TradfriZ2MWorkaround(split_delay_ms=0, hass=hass, entity_id="light.ikea")
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )

    calls = hass.services.async_call.call_args_list
    assert calls[0][0][0] == "mqtt"
    assert calls[0][0][1] == "publish"
    assert calls[1][0][0] == "light"
    assert calls[1][0][1] == "turn_on"
    assert calls[1][0][2]["brightness"] == 200
