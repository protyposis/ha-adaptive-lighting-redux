from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import cast

from homeassistant.components.mqtt.const import (
    CONF_QOS,
    CONF_RETAIN,
)
from homeassistant.components.mqtt.light.schema_json import MqttLightJson
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_component import EntityComponent

from ._helpers import _HassLike


@dataclass(frozen=True)
class MqttPublishCommand:
    topic: str
    payload: str
    qos: int | None = None
    retain: bool | None = None


_COLOR_KEYS = frozenset({"color", "color_temp", "white"})


async def build_color_only_mqtt_command(
    hass: _HassLike,
    entity_id: str,
    color_data: dict[str, object],
) -> MqttPublishCommand | None:
    """Build a color-only MQTT JSON command by capturing the payload that
    ``MqttLightJson.async_turn_on`` would publish for the given *color_data*.

    A throwaway object is created from the live entity's class so that HA's
    own serialization logic is reused without performing a real MQTT publish
    or mutating the live entity.
    """
    try:
        light_platform = cast(EntityComponent[Entity] | None, hass.data.get("light"))
        if light_platform is None:
            return None
        entity = light_platform.get_entity(entity_id)
    except Exception:
        return None

    if entity is None or not isinstance(entity, MqttLightJson):
        return None

    try:
        # shortcut: HA has no public MQTT JSON light encoder; use the standard turn-on fallback if this capture breaks.
        capture = object.__new__(type(entity))
        capture._topic = entity._topic
        capture._config = entity._config
        capture._optimistic = entity._optimistic
        capture._flash_times = entity._flash_times
        capture._color_temp_kelvin = entity._color_temp_kelvin
        capture._attr_supported_color_modes = entity._attr_supported_color_modes
        capture._attr_color_mode = entity._attr_color_mode
        capture.entity_id = entity.entity_id

        captured_topic: str | None = None
        captured_payload: str | None = None

        async def _capture_publish(topic: str, payload: object) -> None:
            nonlocal captured_topic, captured_payload
            captured_topic = topic
            captured_payload = cast(str, payload)

        def _skip_state_write() -> None:
            return None

        object.__setattr__(capture, "async_publish_with_config", _capture_publish)
        object.__setattr__(capture, "async_write_ha_state", _skip_state_write)

        await type(entity).async_turn_on(capture, **color_data)
    except asyncio.CancelledError:
        raise
    except Exception:
        return None

    if captured_topic is None or captured_payload is None:
        return None

    try:
        payload_dict = json.loads(captured_payload)
    except Exception:
        return None

    if not isinstance(payload_dict, dict):
        return None

    payload_dict.pop("state", None)
    payload_dict.pop("transition", None)

    if not payload_dict:
        return None

    if not all(k in _COLOR_KEYS for k in payload_dict):
        return None

    qos = capture._config.get(CONF_QOS)
    retain = capture._config.get(CONF_RETAIN)

    return MqttPublishCommand(
        topic=captured_topic,
        payload=json.dumps(payload_dict),
        qos=qos,
        retain=retain,
    )
