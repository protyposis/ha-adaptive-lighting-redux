from __future__ import annotations

import asyncio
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


class _HassLike(Protocol):
    services: _ServicesLike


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


async def apply_split(
    hass: _HassLike,
    entity_id: str,
    service_data: dict[str, object],
    *,
    split_delay_ms: int = 50,
) -> None:
    brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)
    color_data = _filter_keys(service_data, _COLOR_KEYS)
    passthrough = _passthrough(service_data)
    base = {"entity_id": entity_id, **passthrough}
    transition_value = _coerce_transition_or_none(service_data.get("transition"))

    if brightness_data and color_data and transition_value is not None and transition_value > 0:
        base_no_t = {k: v for k, v in base.items() if k != "transition"}
        bri_call = {**base_no_t, **brightness_data, "transition": transition_value / 2}
        color_call = {**base_no_t, **color_data, "transition": transition_value / 2}
        await hass.services.async_call("light", "turn_on", bri_call, blocking=False)
        await asyncio.sleep(transition_value / 2 + split_delay_ms / 1000)
        await hass.services.async_call("light", "turn_on", color_call, blocking=False)
        return

    if brightness_data and color_data:
        merged = {k: v for k, v in {**base, **brightness_data, **color_data}.items() if k != "transition"}
        await hass.services.async_call("light", "turn_on", merged, blocking=False)
        return

    if brightness_data:
        await hass.services.async_call("light", "turn_on", {**base, **brightness_data}, blocking=False)
        return

    if color_data:
        await hass.services.async_call("light", "turn_on", {**base, **color_data}, blocking=False)
        return

    await hass.services.async_call("light", "turn_on", base, blocking=False)


async def apply_three_call_sequence(
    hass: _HassLike,
    entity_id: str,
    service_data: dict[str, object],
    *,
    split_delay_ms: int = 50,
) -> None:
    transition_value = _coerce_transition_or_none(service_data.get("transition"))
    passthrough_no_transition = {k: v for k, v in _passthrough(service_data).items() if k != "transition"}
    base_snap = {"entity_id": entity_id, "transition": 0, **passthrough_no_transition}

    await hass.services.async_call(
        "light",
        "turn_on",
        {**base_snap, "brightness": 1},
        blocking=False,
    )
    if split_delay_ms > 0:
        await asyncio.sleep(split_delay_ms / 1000)

    color_data = _filter_keys(service_data, _COLOR_KEYS)
    if color_data:
        await hass.services.async_call(
            "light",
            "turn_on",
            {**base_snap, **color_data},
            blocking=False,
        )
        if split_delay_ms > 0:
            await asyncio.sleep(split_delay_ms / 1000)

    final_data = {"entity_id": entity_id, **passthrough_no_transition, **_filter_keys(service_data, _BRIGHTNESS_KEYS)}
    if transition_value is not None:
        final_data["transition"] = transition_value
    await hass.services.async_call("light", "turn_on", final_data, blocking=False)


def _is_connected_via_zigbee2mqtt(device_reg: dr.DeviceRegistry, device: dr.DeviceEntry) -> bool:
    seen: set[str] = set()
    current: dr.DeviceEntry | None = device
    while current is not None and current.id not in seen:
        seen.add(current.id)
        for domain, identifier in current.identifiers:
            if domain == "mqtt" and identifier.startswith("zigbee2mqtt_bridge_"):
                return True
        if current.via_device_id is None:
            return False
        current = device_reg.async_get(current.via_device_id)
    return False
