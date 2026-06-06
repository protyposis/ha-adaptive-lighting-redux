from __future__ import annotations

import ast
import asyncio
import json
import logging
from typing import cast

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from ..const import WorkaroundType
from ._helpers import (
    _BRIGHTNESS_KEYS,
    _COLOR_KEYS,
    _coerce_transition_or_none,
    _filter_keys,
    _HassLike,
    _passthrough,
    apply_split,
)
from ._mqtt_json_light_capture import (
    MqttPublishCommand,
    build_color_only_mqtt_command,
)
from .tradfri import TradfriWorkaround

_LOGGER = logging.getLogger(__name__)


def _find_color_options_sensor(hass: _HassLike, entity_id: str) -> str | None:
    """Find the color_options sensor for a light by looking at its device.

    Looks up the light's entity registry entry to find its device_id,
    then enumerates all entities on that device to find one whose
    entity_id ends with '_color_options'.
    """
    entity_reg = er.async_get(cast(HomeAssistant, hass))
    light_entry = entity_reg.async_get(entity_id)
    device_id = light_entry.device_id if light_entry is not None else None
    _LOGGER.debug("Looking for color_options sensor for %s (device_id=%s)", entity_id, device_id)

    # Fast path: direct mapping (O(1) state lookup)
    object_id = entity_id.split(".", 1)[1]
    direct_sensor_id = f"sensor.{object_id}_color_options"
    if hass.states.get(direct_sensor_id) is not None:
        _LOGGER.debug("Found color_options sensor for %s: %s", entity_id, direct_sensor_id)
        return direct_sensor_id

    # Fallback: registry walk (only when direct mapping fails, e.g., after rename)
    if light_entry is None or light_entry.device_id is None:
        _LOGGER.debug("No color_options sensor found for %s", entity_id)
        return None

    light_device_id = light_entry.device_id
    for entry in entity_reg.entities.values():
        if entry.device_id == light_device_id and entry.entity_id.endswith("_color_options"):
            _LOGGER.debug("Found color_options sensor for %s: %s", entity_id, entry.entity_id)
            return entry.entity_id

    _LOGGER.debug("No color_options sensor found for %s", entity_id)
    return None


def _is_execute_if_off_confirmed(hass: _HassLike, entity_id: str) -> bool:
    """Check if the color_options sensor for this light has execute_if_off=True."""
    sensor_id = _find_color_options_sensor(hass, entity_id)
    if sensor_id is None:
        return False
    state = hass.states.get(sensor_id)
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return False
    try:
        data = json.loads(state.state)
    except json.JSONDecodeError, TypeError:
        try:
            data = ast.literal_eval(state.state)
        except ValueError, SyntaxError:
            return False
    if not isinstance(data, dict):
        return False
    color_options = data.get("color_options")
    if isinstance(color_options, dict):
        return color_options.get("execute_if_off") is True
    if "execute_if_off" in data:
        return data.get("execute_if_off") is True
    return False


class TradfriZ2MWorkaround(TradfriWorkaround):
    """
    IKEA Tradfri via Zigbee2MQTT 2.4.0+: Z2M includes an unfreeze fix which
    prevents ignored commands during color transitions, so the workaround can be
    relaxed. It splits brightness and color into separate sequential commands though,
    to prevent the firmware limitation of unsupported parallel transitions.

    Off-to-on handling:
    Inherits the canonical Tradfri two-step turn-on (minimum-brightness color
    snap, then brightness ramp). The firmware still applies brightness instantly
    when both attributes transition together, so the same workaround applies on
    Z2M.

    Refresh (on-to-on adaptation) handling:
    Sequential split-transition fix: when both brightness and color are present,
    IKEA Tradfri firmware aborts the first transition the moment the second arrives.
    Z2M PR #9273 unfroze parallel commands but exposed this behavior.
    We split each transition to T/2 and sequence the calls with a T/2+safety delay
    so total wall time ≈ T.

    References:
    https://github.com/Koenkk/zigbee-herdsman-converters/pull/9273
    https://github.com/Koenkk/zigbee2mqtt/discussions/27325
    """

    workaround_type = WorkaroundType.TRADFRI_Z2M

    async def async_apply_initial(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)
        color_data = _filter_keys(service_data, _COLOR_KEYS)
        passthrough = _passthrough(service_data)
        transition_value = _coerce_transition_or_none(service_data.get("transition"))

        _LOGGER.debug(
            "async_apply_initial for %s: brightness=%s color=%s transition=%s",
            entity_id,
            bool(brightness_data),
            bool(color_data),
            transition_value,
        )

        if transition_value == 0 or not (brightness_data and color_data):
            _LOGGER.debug("Falling back to inherited two-step for %s", entity_id)
            await super().async_apply_initial(hass, entity_id, service_data)
            return

        confirmed = _is_execute_if_off_confirmed(hass, entity_id)
        _LOGGER.debug("execute_if_off for %s: confirmed=%s", entity_id, confirmed)
        if not confirmed:
            _LOGGER.debug("Falling back to inherited two-step for %s", entity_id)
            await super().async_apply_initial(hass, entity_id, service_data)
            return

        try:
            mqtt_cmd = await build_color_only_mqtt_command(hass, entity_id, color_data)
        except asyncio.CancelledError:
            raise
        except Exception:
            _LOGGER.debug("MQTT command for %s: failed", entity_id)
            _LOGGER.debug("Falling back to inherited two-step for %s", entity_id)
            await super().async_apply_initial(hass, entity_id, service_data)
            return

        _LOGGER.debug("MQTT command for %s: %s", entity_id, "built" if mqtt_cmd else "failed")
        if mqtt_cmd is None:
            _LOGGER.debug("Falling back to inherited two-step for %s", entity_id)
            await super().async_apply_initial(hass, entity_id, service_data)
            return

        try:
            _LOGGER.debug("Taking optimized path for %s", entity_id)
            await self._publish_color_and_brightness(
                hass, entity_id, mqtt_cmd, passthrough, brightness_data, transition_value
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            _LOGGER.debug("Falling back to inherited two-step for %s", entity_id)
            await super().async_apply_initial(hass, entity_id, service_data)

    async def _publish_color_and_brightness(
        self,
        hass: _HassLike,
        entity_id: str,
        mqtt_cmd: MqttPublishCommand,
        passthrough: dict[str, object],
        brightness_data: dict[str, object],
        transition_value: float | None,
    ) -> None:
        await hass.services.async_call(
            "mqtt",
            "publish",
            {
                "topic": mqtt_cmd.topic,
                "payload": mqtt_cmd.payload,
                "qos": mqtt_cmd.qos,
                "retain": mqtt_cmd.retain,
            },
            blocking=False,
        )

        brightness_call: dict[str, object] = {
            "entity_id": entity_id,
            **passthrough,
            **brightness_data,
        }
        if transition_value is not None:
            brightness_call["transition"] = transition_value
        await hass.services.async_call("light", "turn_on", brightness_call, blocking=False)

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_split(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)
