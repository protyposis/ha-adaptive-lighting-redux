from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Protocol

from homeassistant.helpers import device_registry as dr

_BRIGHTNESS_KEYS = frozenset({"brightness", "brightness_pct"})
_COLOR_KEYS = frozenset(
    {
        "color_temp_kelvin",
        "color_temp",
        "hs_color",
        "rgb_color",
        "rgbw_color",
        "rgbww_color",
        "xy_color",
    }
)


class _ServicesLike(Protocol):
    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, object] | None = None,
        *,
        blocking: bool = False,
    ) -> None: ...


class _StateLike(Protocol):
    state: str


class _StatesLike(Protocol):
    def get(self, entity_id: str, **kwargs: object) -> _StateLike | None: ...


class _BusLike(Protocol):
    def async_listen(
        self, event_type: str, callback: Callable[..., object], **kwargs: object
    ) -> Callable[[], None]: ...


class _HassLike(Protocol):
    services: _ServicesLike
    states: _StatesLike
    bus: _BusLike
    data: dict[str, object]


def _filter_keys(service_data: dict[str, object], keys: frozenset[str]) -> dict[str, object]:
    return {k: v for k, v in service_data.items() if k in keys}


def _passthrough(service_data: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in service_data.items() if k not in _BRIGHTNESS_KEYS and k not in _COLOR_KEYS}


def _coerce_transition(value: object) -> float:
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return 0.0


def _coerce_transition_or_none(value: object) -> float | None:
    if value is None:
        return None
    return _coerce_transition(value)


async def _async_sleep(delay: float) -> None:
    # Test seam: patch this wrapper, not asyncio.sleep, because asyncio is a shared module
    # and HA/pytest rely on the real global sleep for task draining and cleanup.
    await asyncio.sleep(delay)


async def apply_single(
    hass: _HassLike,
    entity_id: str,
    service_data: dict[str, object],
    *,
    force_transition: float | None = None,
) -> None:
    data: dict[str, object] = {"entity_id": entity_id, **service_data}
    if force_transition is not None:
        data["transition"] = force_transition
    await hass.services.async_call("light", "turn_on", data, blocking=False)


def should_split_transition(service_data: Mapping[str, object], transition: float) -> bool:
    """Whether an on-to-on command needs separate brightness and color ramps."""
    return transition > 0 and not _BRIGHTNESS_KEYS.isdisjoint(service_data) and not _COLOR_KEYS.isdisjoint(service_data)


async def apply_split(
    hass: _HassLike,
    entity_id: str,
    service_data: dict[str, object],
    *,
    split_delay_ms: int = 50,
) -> None:
    """Apply a light.turn_on command, splitting simultaneous brightness+color
    transitions into two sequential half-duration calls,  so total wall time
    stays ≈ T and the bulb processes each attribute independently.

    This is useful for lights that do not support simultaneous transition of
    brightness and color (e.g. IKEA Tradfri).

    This is not at pleasing to the eye as a parallel transition, but better
    than an ignored change or immediate change.

    When only one attribute dimension is present, or transition is 0/absent,
    a single light.turn_on call is issued with the original service_data
    unchanged.
    """
    transition_value = _coerce_transition_or_none(service_data.get("transition"))

    if transition_value is not None and should_split_transition(service_data, transition_value):
        base = {"entity_id": entity_id, **_passthrough(service_data), "transition": transition_value / 2}
        bri_call = {**base, **_filter_keys(service_data, _BRIGHTNESS_KEYS)}
        color_call = {**base, **_filter_keys(service_data, _COLOR_KEYS)}
        await hass.services.async_call("light", "turn_on", bri_call, blocking=False)
        await _async_sleep(transition_value / 2 + split_delay_ms / 1000)
        await hass.services.async_call("light", "turn_on", color_call, blocking=False)
        return

    await hass.services.async_call("light", "turn_on", {"entity_id": entity_id, **service_data}, blocking=False)


async def apply_two_step_turn_on(
    hass: _HassLike,
    entity_id: str,
    service_data: dict[str, object],
    *,
    split_delay_ms: int = 50,
) -> None:
    """Two-step off-to-on sequence for lights that do not support simultaneous
    transition of brightness and color (e.g. IKEA Tradfri).

    The firmware bug: when receiving a single command that transitions both
    brightness and color, the bulb switches brightness instantly and transitions
    only the color. The workaround turns the light on at minimum brightness with
    the target color applied (transition=0), then transitions brightness up to
    the target. The light appears to turn on directly at the desired color and
    then fade in.

    Alternative: split the transition into two half-duration commands (one for
    brightness, one for color) — same approach as upstream Adaptive Lighting's
    `separate_turn_on_commands`. Turning on directly at the right color feels
    more natural, so this helper uses the two-step approach instead.

    Step 1 — minimum-brightness snap (`transition=0`, `brightness=1`) combined
        with the target color. Issued only when both brightness and color are in
        the patch.
    Step 2 — brightness ramp to the target using the user-supplied transition
        (or the firmware default if transition was omitted).

    Partial-data fast paths (no two-step needed):
      - No color in the patch → single command with the target brightness and
        optional transition. The parallel-transition bug needs both attributes
        present to fire.
      - No brightness in the patch → single command with the target color and
        optional transition. This path still triggers the Tradfri
        "unresponsiveness during color transitions" bug, but the broader
        workaround (the canonical Tradfri mode strips transitions on refresh)
        handles that elsewhere.

    `split_delay_ms` inserts a small gap between the two calls in the two-step
    case to give the Zigbee stack and firmware a moment to settle.
    """
    transition_value = _coerce_transition_or_none(service_data.get("transition"))
    passthrough_no_transition = {k: v for k, v in _passthrough(service_data).items() if k != "transition"}
    color_data = _filter_keys(service_data, _COLOR_KEYS)
    brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)

    if not (brightness_data and color_data):
        single: dict[str, object] = {
            "entity_id": entity_id,
            **passthrough_no_transition,
            **brightness_data,
            **color_data,
        }
        if transition_value is not None:
            single["transition"] = transition_value
        await hass.services.async_call("light", "turn_on", single, blocking=False)
        return

    step1 = {
        "entity_id": entity_id,
        "transition": 0,
        "brightness": 1,
        **passthrough_no_transition,
        **color_data,
    }
    await hass.services.async_call("light", "turn_on", step1, blocking=False)

    if split_delay_ms > 0:
        await _async_sleep(split_delay_ms / 1000)

    step2: dict[str, object] = {"entity_id": entity_id, **passthrough_no_transition, **brightness_data}
    if transition_value is not None:
        step2["transition"] = transition_value
    await hass.services.async_call("light", "turn_on", step2, blocking=False)


def _is_connected_via_zigbee2mqtt(device_reg: dr.DeviceRegistry, device: dr.DeviceEntry) -> bool:
    seen: set[str] = set()
    while device.id not in seen:
        seen.add(device.id)
        for domain, identifier in device.identifiers:
            if domain == "mqtt" and identifier.startswith("zigbee2mqtt_bridge_"):
                return True
        if device.via_device_id is None:
            return False
        via_device = device_reg.async_get(device.via_device_id)
        if not isinstance(via_device, dr.DeviceEntry):
            return False
        device = via_device
    return False
