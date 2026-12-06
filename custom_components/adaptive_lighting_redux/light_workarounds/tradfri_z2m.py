from __future__ import annotations

import ast
import asyncio
import json
import logging
from collections.abc import Mapping
from typing import Final, cast

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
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
    should_split_transition,
)
from ._mqtt_json_light_capture import (
    MqttPublishCommand,
    build_color_only_mqtt_command,
)
from .tradfri import TradfriWorkaround

_LOGGER = logging.getLogger(__name__)

# IKEA bulb models connected via Zigbee2MQTT that do not reliably support
# setting color while off. The Z2M workaround skips the execute_if_off
# optimization for these models and falls back to the split turn-on path,
# while keeping the smoother Z2M refresh behavior.
_NO_COLOR_EXECUTE_IF_OFF_MODEL_CODES: Final[frozenset[str]] = frozenset(
    {
        "led1733g7",
        "led1835c6",
        "led1545g12",
        "led1537r6",
        "led1739r5",
    }
)


def _is_color_execute_if_off_supported(hass: _HassLike, entity_id: str) -> bool:
    """Return True unless the light's device model is known to lack color execute_if_off.

    These models do not reliably support the Zigbee2MQTT set-color-when-off
    optimization, so the optimized execute_if_off path is skipped for them.
    When the model cannot be determined, the optimization is allowed by default.
    """
    entity_reg = er.async_get(cast(HomeAssistant, hass))
    entity_entry = entity_reg.async_get(entity_id)
    if entity_entry is None or entity_entry.device_id is None:
        return True

    device_reg = dr.async_get(cast(HomeAssistant, hass))
    device = device_reg.async_get(entity_entry.device_id)
    if not isinstance(device, dr.DeviceEntry):
        return True

    model = (device.model or "").lower()
    return not any(model_code in model for model_code in _NO_COLOR_EXECUTE_IF_OFF_MODEL_CODES)


def _find_color_options_sensor(hass: _HassLike, entity_id: str) -> str | None:
    """Find the color_options sensor for a light by looking at its device.

    Looks up the light's entity registry entry to find its device_id,
    then enumerates all entities on that device to find one whose
    entity_id ends with '_color_options'.
    """
    entity_reg = er.async_get(cast(HomeAssistant, hass))
    light_entry = entity_reg.async_get(entity_id)

    # Fast path: direct mapping (O(1) state lookup)
    object_id = entity_id.split(".", 1)[1]
    direct_sensor_id = f"sensor.{object_id}_color_options"
    if hass.states.get(direct_sensor_id) is not None:
        return direct_sensor_id

    # Fallback: registry walk (only when direct mapping fails, e.g., after rename)
    if light_entry is None or light_entry.device_id is None:
        return None

    light_device_id = light_entry.device_id
    for entry in entity_reg.entities.values():
        if entry.device_id == light_device_id and entry.entity_id.endswith("_color_options"):
            return entry.entity_id

    return None


def _is_color_execute_if_off_confirmed(hass: _HassLike, entity_id: str) -> bool:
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


async def _publish_color_and_brightness(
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


class TradfriZ2MWorkaround(TradfriWorkaround):
    """
    IKEA Tradfri via Zigbee2MQTT 2.4.0+: Z2M includes an unfreeze fix which
    prevents ignored commands during color transitions, so the workaround can
    be relaxed. It splits brightness and color into separate sequential commands though,
    to prevent the firmware limitation of unsupported parallel transitions.

    Off-to-on handling:
    Inherits the canonical Tradfri split turn-on (brightness and color sent as
    two sequential half-transition calls). The firmware still applies brightness
    instantly when both attributes transition together, so the same workaround
    applies on Z2M.

    When the Z2M color_options sensor reports execute_if_off=true, an optimized
    path is used: color is sent directly via MQTT while the bulb is still off,
    then brightness is applied with light.turn_on. This avoids the visible
    split-transition sequence.

    Models that do not reliably support set-color-when-off are detected at
    construction time and skip the optimized execute_if_off path, falling back
    to the same split turn-on as canonical Tradfri.

    Refresh (on-to-on adaptation) handling:
    Sequential split-transition fix: when both brightness and color are present,
    IKEA Tradfri firmware aborts the first transition the moment the second arrives.
    Z2M PR #9273 unfroze parallel commands but exposed this behavior.
    We split each transition to T/2 and sequence the calls with a T/2+safety delay
    so total wall time ≈ T.

    References:
    https://github.com/Koenkk/zigbee-herdsman-converters/pull/9273
    https://github.com/Koenkk/zigbee-herdsman-converters/pull/6163
    https://github.com/Koenkk/zigbee2mqtt/discussions/27325
    """

    workaround_type = WorkaroundType.TRADFRI_Z2M

    def __init__(
        self,
        *,
        split_delay_ms: int = 50,
        hass: _HassLike | None = None,
        entity_id: str | None = None,
    ) -> None:
        super().__init__(split_delay_ms=split_delay_ms, hass=hass, entity_id=entity_id)
        self._color_execute_if_off = (
            _is_color_execute_if_off_supported(hass, entity_id) if hass is not None and entity_id is not None else True
        )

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

        has_both = bool(brightness_data and color_data)
        instant = transition_value == 0
        use_color_execute_if_off = False
        mqtt_cmd: MqttPublishCommand | None = None
        took_optimized = False

        if has_both and not instant and self._color_execute_if_off:
            use_color_execute_if_off = _is_color_execute_if_off_confirmed(hass, entity_id)
            if use_color_execute_if_off:
                try:
                    mqtt_cmd = await build_color_only_mqtt_command(hass, entity_id, color_data)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    pass

                if mqtt_cmd is not None:
                    try:
                        await _publish_color_and_brightness(
                            hass, entity_id, mqtt_cmd, passthrough, brightness_data, transition_value
                        )
                        took_optimized = True
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        pass

        _LOGGER.debug(
            "Turn-on %s: brightness=%s color=%s transition=%s color_execute_if_off=%s mqtt=%s → %s",
            entity_id,
            bool(brightness_data),
            bool(color_data),
            transition_value,
            use_color_execute_if_off,
            "built" if mqtt_cmd else "none",
            "optimized" if took_optimized else "fallback",
        )

        if not took_optimized:
            await super().async_apply_initial(hass, entity_id, service_data)

    def refresh_requires_rewrite(self, service_data: Mapping[str, object], transition: float | None) -> bool:
        return transition is not None and should_split_transition(service_data, transition)

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_split(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)
