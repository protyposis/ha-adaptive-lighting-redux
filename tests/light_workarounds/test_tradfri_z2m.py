from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from adaptive_lighting_redux.light_workarounds import TradfriZ2MWorkaround
from adaptive_lighting_redux.light_workarounds._mqtt_json_light_capture import (
    MqttPublishCommand,
)
from adaptive_lighting_redux.light_workarounds.tradfri_z2m import (
    _is_execute_if_off_confirmed,
    _wait_for_execute_if_off_confirmation,
)

from .helpers import make_hass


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
async def test_tradfri_z2m_initial_without_transition_uses_two_step() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000},
    )
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list

    first = calls[0][0][2]
    assert first == {
        "entity_id": "light.ikea",
        "transition": 0,
        "brightness": 1,
        "color_temp_kelvin": 4000,
    }

    second = calls[1][0][2]
    assert second == {"entity_id": "light.ikea", "brightness": 200}
    assert "transition" not in second


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_two_step_when_transition_and_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list

    first = calls[0][0][2]
    assert first == {
        "entity_id": "light.ikea",
        "transition": 0,
        "brightness": 1,
        "color_temp_kelvin": 4000,
    }

    second = calls[1][0][2]
    assert second == {"entity_id": "light.ikea", "transition": 10, "brightness": 200}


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
    assert _is_execute_if_off_confirmed(hass, "light.living_room") is True


@pytest.mark.asyncio
async def test_execute_if_off_explicit_false() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = '{"color_options": {"execute_if_off": false}}'
    hass.states.get.return_value = state
    assert _is_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_missing_sensor() -> None:
    hass = make_hass()
    hass.states.get.return_value = None
    assert _is_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_unknown_state() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = "unknown"
    hass.states.get.return_value = state
    assert _is_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_unavailable_state() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = "unavailable"
    hass.states.get.return_value = state
    assert _is_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_malformed_json() -> None:
    hass = make_hass()
    state = MagicMock()
    state.state = "not json"
    hass.states.get.return_value = state
    assert _is_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_execute_if_off_missing_key() -> None:
    hass = make_hass()

    state1 = MagicMock()
    state1.state = '{"other_key": true}'
    hass.states.get.return_value = state1
    assert _is_execute_if_off_confirmed(hass, "light.living_room") is False

    state2 = MagicMock()
    state2.state = '{"color_options": {}}'
    hass.states.get.return_value = state2
    assert _is_execute_if_off_confirmed(hass, "light.living_room") is False


@pytest.mark.asyncio
async def test_wait_for_confirmation_timeout() -> None:
    hass = make_hass()
    hass.states.get.return_value = None

    unsub = MagicMock()
    hass.bus.async_listen.return_value = unsub

    result = await _wait_for_execute_if_off_confirmation(hass, "light.living_room", timeout_s=0.1)
    assert result is False
    unsub.assert_called_once()


@pytest.mark.asyncio
async def test_wait_for_confirmation_cancelled() -> None:
    hass = make_hass()
    hass.states.get.return_value = None

    task = asyncio.create_task(_wait_for_execute_if_off_confirmation(hass, "light.living_room", timeout_s=10.0))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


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
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
        patch(
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_execute_if_off_confirmed",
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
async def test_enable_then_optimized_path() -> None:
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
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
        patch(
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_execute_if_off_confirmed",
            return_value=False,
        ),
        patch(
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m._wait_for_execute_if_off_confirmation",
            new_callable=AsyncMock,
            return_value=True,
        ),
    ):
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )

    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list

    assert calls[0][0][0] == "mqtt"
    assert calls[0][0][1] == "publish"
    enable_data = calls[0][0][2]
    assert enable_data["topic"] == mqtt_cmd.topic
    assert json.loads(enable_data["payload"]) == {"color_options": {"execute_if_off": True}}

    assert calls[1][0][0] == "mqtt"
    assert calls[1][0][1] == "publish"
    color_data = calls[1][0][2]
    assert color_data["payload"] == mqtt_cmd.payload

    assert calls[2][0][0] == "light"
    assert calls[2][0][1] == "turn_on"
    light_data = calls[2][0][2]
    assert light_data["brightness"] == 200
    assert light_data["transition"] == 10
    assert "color_temp_kelvin" not in light_data


@pytest.mark.asyncio
async def test_fallback_when_helper_returns_none() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)

    with patch(
        "adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
        new_callable=AsyncMock,
        return_value=None,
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
async def test_fallback_when_confirmation_timeout() -> None:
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
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
        patch(
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_execute_if_off_confirmed",
            return_value=False,
        ),
        patch(
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m._wait_for_execute_if_off_confirmation",
            new_callable=AsyncMock,
            return_value=False,
        ),
    ):
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )

    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list

    assert calls[0][0][0] == "mqtt"
    assert calls[1][0][0] == "light"
    assert calls[2][0][0] == "light"


@pytest.mark.asyncio
async def test_fallback_when_publish_raises() -> None:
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
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
        patch(
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_execute_if_off_confirmed",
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
    mqtt_cmd = MqttPublishCommand(
        topic="zigbee2mqtt/light_ikea/set",
        payload='{"color_temp": 4000}',
        qos=0,
        retain=False,
    )

    with (
        patch(
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m.build_color_only_mqtt_command",
            new_callable=AsyncMock,
            return_value=mqtt_cmd,
        ),
        patch(
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m._is_execute_if_off_confirmed",
            return_value=False,
        ),
        patch(
            "adaptive_lighting_redux.light_workarounds.tradfri_z2m._wait_for_execute_if_off_confirmation",
            new_callable=AsyncMock,
            side_effect=asyncio.CancelledError,
        ),
        pytest.raises(asyncio.CancelledError),
    ):
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
        )
