from __future__ import annotations

import asyncio
import json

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


def _get_color_options_sensor_id(entity_id: str) -> str:
    """Map light.foo_bar to sensor.foo_bar_color_options."""
    _, object_id = entity_id.split(".", 1)
    return f"sensor.{object_id}_color_options"


def _is_execute_if_off_confirmed(hass: _HassLike, entity_id: str) -> bool:
    """Check if sensor.<object_id>_color_options has execute_if_off=True."""
    sensor_id = _get_color_options_sensor_id(entity_id)
    state = hass.states.get(sensor_id)
    if state is None or state.state in ("unknown", "unavailable"):
        return False
    try:
        data = json.loads(state.state)
    except json.JSONDecodeError, TypeError:
        return False
    if not isinstance(data, dict):
        return False
    color_options = data.get("color_options")
    if not isinstance(color_options, dict):
        return False
    return color_options.get("execute_if_off") is True


async def _wait_for_execute_if_off_confirmation(hass: _HassLike, entity_id: str, timeout_s: float = 2.0) -> bool:
    """Wait for execute_if_off to become true via state change events."""
    if _is_execute_if_off_confirmed(hass, entity_id):
        return True

    sensor_id = _get_color_options_sensor_id(entity_id)
    future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()

    def _on_state_changed(event: object) -> None:
        if future.done():
            return
        event_data = getattr(event, "data", None)
        if not isinstance(event_data, dict):
            return
        if event_data.get("entity_id") != sensor_id:
            return
        if _is_execute_if_off_confirmed(hass, entity_id):
            future.set_result(True)

    unsub = hass.bus.async_listen("state_changed", _on_state_changed)
    try:
        return await asyncio.wait_for(future, timeout=timeout_s)
    except TimeoutError:
        return False
    finally:
        unsub()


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

        if transition_value == 0:
            await super().async_apply_initial(hass, entity_id, service_data)
            return

        if not (brightness_data and color_data):
            await super().async_apply_initial(hass, entity_id, service_data)
            return

        try:
            mqtt_cmd = await build_color_only_mqtt_command(hass, entity_id, color_data)
        except asyncio.CancelledError:
            raise
        except Exception:
            await super().async_apply_initial(hass, entity_id, service_data)
            return

        if mqtt_cmd is None:
            await super().async_apply_initial(hass, entity_id, service_data)
            return

        try:
            if _is_execute_if_off_confirmed(hass, entity_id):
                await self._publish_color_and_brightness(
                    hass, entity_id, mqtt_cmd, passthrough, brightness_data, transition_value
                )
                return

            await hass.services.async_call(
                "mqtt",
                "publish",
                {
                    "topic": mqtt_cmd.topic,
                    "payload": json.dumps({"color_options": {"execute_if_off": True}}),
                    "qos": mqtt_cmd.qos,
                    "retain": mqtt_cmd.retain,
                },
                blocking=False,
            )

            confirmed = await _wait_for_execute_if_off_confirmation(hass, entity_id, timeout_s=2.0)
            if confirmed:
                await self._publish_color_and_brightness(
                    hass, entity_id, mqtt_cmd, passthrough, brightness_data, transition_value
                )
                return

            await super().async_apply_initial(hass, entity_id, service_data)
        except asyncio.CancelledError:
            raise
        except Exception:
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
