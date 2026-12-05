from __future__ import annotations

import json
from collections.abc import Generator
from typing import cast
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_fire_mqtt_message

from custom_components.adaptive_lighting_redux.light_workarounds._helpers import _HassLike
from custom_components.adaptive_lighting_redux.light_workarounds._mqtt_json_light_capture import (
    MqttPublishCommand,
    build_color_only_mqtt_command,
)


def _as_hass_like(hass: HomeAssistant) -> _HassLike:
    """Cast a real HomeAssistant to the protocol expected by workaround helpers.

    Pyright rejects a real ``HomeAssistant`` as incompatible with ``_HassLike``
    because protocol attributes are invariant when mutable. The runtime behaviour
    is correct; the cast silences the false-positive without adding a file-level
    suppression header.
    """
    return cast(_HassLike, hass)


pytestmark = [
    pytest.mark.asyncio,
    # Core's MQTT dependency initializes HTTP and writes the legacy app["hass"] key.
    pytest.mark.filterwarnings(
        "ignore:It is recommended to use web.AppKey instances for keys:"
        "aiohttp.web_exceptions.NotAppKeyWarning:homeassistant.components.http.server"
    ),
]


@pytest.fixture(autouse=True)
def no_mqtt_misc_timer() -> Generator[None]:
    """Prevent the MQTT misc periodic timer — we only need discovered entities, not a live connection."""
    with patch(
        "homeassistant.components.mqtt.client.MQTT._async_start_misc_periodic",
        lambda self: None,
    ):
        yield


async def _discover_mqtt_json_light(
    hass: HomeAssistant,
    *,
    object_id: str = "test_mqtt_light",
    name: str = "Test MQTT Light",
    command_topic: str = "zigbee2mqtt/test_light/set",
    state_topic: str = "zigbee2mqtt/test_light/state",
    supported_color_modes: list[str] | None = None,
    color_temp_kelvin: bool = True,
    qos: int = 1,
    retain: bool = False,
) -> str:
    """Discover an MQTT JSON light and return its entity_id."""
    payload: dict[str, object] = {
        "name": name,
        "schema": "json",
        "command_topic": command_topic,
        "state_topic": state_topic,
        "qos": qos,
        "retain": retain,
    }
    if supported_color_modes is not None:
        payload["supported_color_modes"] = supported_color_modes
    if color_temp_kelvin:
        payload["color_temp_kelvin"] = True

    async_fire_mqtt_message(
        hass,
        f"homeassistant/light/{object_id}/config",
        json.dumps(payload),
    )
    await hass.async_block_till_done()

    return f"light.{object_id}"


async def test_color_temp_capture(hass: HomeAssistant, mqtt_mock) -> None:
    """Capture a color-temp-only command from a live MQTT JSON light."""
    await async_setup_component(hass, "light", {})
    await hass.async_block_till_done()

    entity_id = await _discover_mqtt_json_light(
        hass,
        command_topic="zigbee2mqtt/light_1/set",
        supported_color_modes=["color_temp"],
    )

    result = await build_color_only_mqtt_command(_as_hass_like(hass), entity_id, {"color_temp_kelvin": 4000})

    assert result is not None
    assert isinstance(result, MqttPublishCommand)
    assert result.topic == "zigbee2mqtt/light_1/set"
    payload = json.loads(result.payload)
    assert "state" not in payload
    assert "transition" not in payload
    assert payload == {"color_temp": 4000}


async def test_rgb_color_capture(hass: HomeAssistant, mqtt_mock) -> None:
    """Capture an RGB color-only command from a live MQTT JSON light."""
    await async_setup_component(hass, "light", {})
    await hass.async_block_till_done()

    entity_id = await _discover_mqtt_json_light(
        hass,
        object_id="rgb_light",
        name="RGB Light",
        command_topic="zigbee2mqtt/rgb_light/set",
        supported_color_modes=["rgb"],
    )

    result = await build_color_only_mqtt_command(_as_hass_like(hass), entity_id, {"rgb_color": (255, 128, 0)})

    assert result is not None
    assert result.topic == "zigbee2mqtt/rgb_light/set"
    payload = json.loads(result.payload)
    assert "state" not in payload
    assert "transition" not in payload
    assert "color" in payload
    assert payload["color"]["r"] == 255
    assert payload["color"]["g"] == 128
    assert payload["color"]["b"] == 0


async def test_preserves_qos_and_retain_from_config(hass: HomeAssistant, mqtt_mock) -> None:
    """The captured command must carry the entity's configured QoS and retain flags."""
    await async_setup_component(hass, "light", {})
    await hass.async_block_till_done()

    entity_id = await _discover_mqtt_json_light(
        hass,
        command_topic="test/topic",
        supported_color_modes=["color_temp"],
        qos=2,
        retain=True,
    )

    result = await build_color_only_mqtt_command(_as_hass_like(hass), entity_id, {"color_temp_kelvin": 3000})

    assert result is not None
    assert result.qos == 2
    assert result.retain is True


async def test_real_entity_state_not_mutated(hass: HomeAssistant, mqtt_mock) -> None:
    """Calling the helper must not change the live entity's HA state."""
    await async_setup_component(hass, "light", {})
    await hass.async_block_till_done()

    entity_id = await _discover_mqtt_json_light(
        hass,
        supported_color_modes=["color_temp"],
    )

    state_before = hass.states.get(entity_id)
    assert state_before is not None

    result = await build_color_only_mqtt_command(_as_hass_like(hass), entity_id, {"color_temp_kelvin": 4000})

    assert result is not None
    state_after = hass.states.get(entity_id)
    assert state_after is not None
    assert state_after.state == state_before.state
    assert state_after.attributes == state_before.attributes


async def test_non_mqtt_entity_returns_none(hass: HomeAssistant, mqtt_mock) -> None:
    """A non-MQTT light entity must cause the helper to return None."""
    await async_setup_component(hass, "light", {})
    await hass.async_block_till_done()

    # Only the MQTT light is present; ask for a fictitious entity
    result = await build_color_only_mqtt_command(_as_hass_like(hass), "light.nonexistent", {"color_temp_kelvin": 4000})
    assert result is None


async def test_missing_light_platform_returns_none(hass: HomeAssistant, mqtt_mock) -> None:
    """If the light platform is not loaded the helper must return None."""
    # Do NOT set up the light domain
    result = await build_color_only_mqtt_command(_as_hass_like(hass), "light.anything", {"color_temp_kelvin": 4000})
    assert result is None
