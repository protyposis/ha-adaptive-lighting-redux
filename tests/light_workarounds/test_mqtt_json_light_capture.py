from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.light.const import ColorMode
from homeassistant.components.mqtt.const import (
    CONF_COMMAND_TOPIC,
    CONF_QOS,
    CONF_RETAIN,
)
from homeassistant.components.mqtt.light.schema_json import MqttLightJson

from custom_components.adaptive_lighting_redux.light_workarounds._mqtt_json_light_capture import (
    MqttPublishCommand,
    build_color_only_mqtt_command,
)


def _make_mock_entity(
    *,
    optimistic: bool = False,
    color_temp_kelvin: bool = True,
    supported_color_modes: set[ColorMode] | None = None,
    color_mode: ColorMode = ColorMode.COLOR_TEMP,
    command_topic: str = "test/topic",
    qos: int = 1,
    retain: bool = True,
) -> MqttLightJson:
    entity = object.__new__(MqttLightJson)
    entity._topic = {CONF_COMMAND_TOPIC: command_topic}
    entity._config = {
        CONF_QOS: qos,
        CONF_RETAIN: retain,
        "brightness": True,
        "brightness_scale": 255,
        "color_temp_kelvin": color_temp_kelvin,
    }
    entity._optimistic = optimistic
    entity._flash_times = {"flash_time_short": 2, "flash_time_long": 10}
    entity._color_temp_kelvin = color_temp_kelvin
    entity._attr_supported_color_modes = supported_color_modes or {ColorMode.COLOR_TEMP}
    entity._attr_color_mode = color_mode
    entity.entity_id = "light.test"
    return entity


def _make_hass_with_entity(entity: MqttLightJson | None = None) -> MagicMock:
    hass = MagicMock()
    light_platform = MagicMock()
    light_platform.get_entity = MagicMock(return_value=entity)
    hass.data = {"light": light_platform}
    return hass


@pytest.mark.asyncio
async def test_success_captures_topic_and_strips_state_transition() -> None:
    entity = _make_mock_entity(command_topic="zigbee2mqtt/light_1/set")
    hass = _make_hass_with_entity(entity)

    result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})

    assert result is not None
    assert isinstance(result, MqttPublishCommand)
    assert result.topic == "zigbee2mqtt/light_1/set"
    payload = json.loads(result.payload)
    assert "state" not in payload
    assert "transition" not in payload
    assert payload == {"color_temp": 4000}


@pytest.mark.asyncio
async def test_preserves_qos_and_retain_from_config() -> None:
    entity = _make_mock_entity(qos=2, retain=False)
    hass = _make_hass_with_entity(entity)

    result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 3000})

    assert result is not None
    assert result.qos == 2
    assert result.retain is False


@pytest.mark.asyncio
async def test_no_live_entity_returns_none() -> None:
    hass = _make_hass_with_entity(None)
    result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})
    assert result is None


@pytest.mark.asyncio
async def test_non_mqtt_entity_returns_none() -> None:
    hass = MagicMock()
    light_platform = MagicMock()
    light_platform.get_entity = MagicMock(return_value=MagicMock())
    hass.data = {"light": light_platform}

    result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})
    assert result is None


@pytest.mark.asyncio
async def test_missing_required_private_fields_returns_none() -> None:
    entity = object.__new__(MqttLightJson)
    entity._topic = {CONF_COMMAND_TOPIC: "test/topic"}
    entity._optimistic = False
    entity._flash_times = {}
    entity._color_temp_kelvin = True
    entity._attr_supported_color_modes = {ColorMode.COLOR_TEMP}
    entity._attr_color_mode = ColorMode.COLOR_TEMP
    entity.entity_id = "light.test"
    # _config is intentionally missing

    hass = _make_hass_with_entity(entity)
    result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})
    assert result is None


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", ["not-json", "null", '["not a command"]'])
async def test_invalid_json_payload_returns_none(payload: str) -> None:
    entity = _make_mock_entity()
    hass = _make_hass_with_entity(entity)

    async def bad_turn_on(self, **kwargs):
        await self.async_publish_with_config("test/topic", payload)

    with patch.object(MqttLightJson, "async_turn_on", bad_turn_on):
        result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})
        assert result is None


@pytest.mark.asyncio
async def test_empty_payload_after_stripping_returns_none() -> None:
    entity = _make_mock_entity()
    hass = _make_hass_with_entity(entity)

    async def minimal_turn_on(self, **kwargs):
        await self.async_publish_with_config("test/topic", '{"state": "ON", "transition": 1}')

    with patch.object(MqttLightJson, "async_turn_on", minimal_turn_on):
        result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})
        assert result is None


@pytest.mark.asyncio
async def test_real_entity_not_mutated() -> None:
    entity = _make_mock_entity(optimistic=True)
    original_color_mode = entity._attr_color_mode
    original_brightness = getattr(entity, "_attr_brightness", None)

    hass = _make_hass_with_entity(entity)
    result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})

    assert result is not None
    assert entity._attr_color_mode == original_color_mode
    assert getattr(entity, "_attr_brightness", None) == original_brightness


@pytest.mark.asyncio
async def test_rgb_color_success() -> None:
    entity = _make_mock_entity(
        supported_color_modes={ColorMode.RGB},
        color_mode=ColorMode.RGB,
        command_topic="zigbee2mqtt/rgb_light/set",
    )
    hass = _make_hass_with_entity(entity)

    result = await build_color_only_mqtt_command(hass, "light.test", {"rgb_color": (255, 128, 0)})

    assert result is not None
    assert result.topic == "zigbee2mqtt/rgb_light/set"
    payload = json.loads(result.payload)
    assert "state" not in payload
    assert "transition" not in payload
    assert "color" in payload
    assert payload["color"]["r"] == 255
    assert payload["color"]["g"] == 128
    assert payload["color"]["b"] == 0


@pytest.mark.asyncio
async def test_payload_with_non_color_keys_returns_none() -> None:
    entity = _make_mock_entity()
    hass = _make_hass_with_entity(entity)

    async def mixed_turn_on(self, **kwargs):
        await self.async_publish_with_config("test/topic", '{"state": "ON", "color_temp": 4000, "brightness": 200}')

    with patch.object(MqttLightJson, "async_turn_on", mixed_turn_on):
        result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})
        assert result is None


@pytest.mark.asyncio
async def test_missing_light_platform_returns_none() -> None:
    hass = MagicMock()
    hass.data = {}
    result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})
    assert result is None


@pytest.mark.asyncio
async def test_get_entity_raises_returns_none() -> None:
    hass = MagicMock()
    light_platform = MagicMock()
    light_platform.get_entity = MagicMock(side_effect=RuntimeError("boom"))
    hass.data = {"light": light_platform}

    result = await build_color_only_mqtt_command(hass, "light.test", {"color_temp_kelvin": 4000})
    assert result is None
