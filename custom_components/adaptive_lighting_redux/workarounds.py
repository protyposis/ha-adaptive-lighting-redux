from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import WorkaroundType

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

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


def resolve_workaround_type(hass: HomeAssistant, entity_id: str) -> WorkaroundType:
    entity_entry = er.async_get(hass).async_get(entity_id)
    if entity_entry is None or entity_entry.device_id is None:
        return WorkaroundType.NONE

    device_reg = dr.async_get(hass)
    device = device_reg.async_get(entity_entry.device_id)
    if device is None:
        return WorkaroundType.NONE

    manufacturer = (device.manufacturer or "").lower()
    model = (device.model or "").lower()
    combined = f"{manufacturer} {model}"

    if "ikea" not in combined or "tradfri" not in combined:
        return WorkaroundType.NONE

    if _is_connected_via_zigbee2mqtt(device_reg, device):
        return WorkaroundType.TRADFRI_Z2M

    return WorkaroundType.TRADFRI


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


@runtime_checkable
class WorkaroundPlugin(Protocol):
    workaround_type: WorkaroundType

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None: ...

    async def async_apply_initial(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None: ...


class NoWorkaround:
    workaround_type = WorkaroundType.NONE

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await self._async_apply_single(hass, entity_id, service_data)

    async def async_apply_initial(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await self._async_apply_single(hass, entity_id, service_data)

    @staticmethod
    async def _async_apply_single(
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        data = {"entity_id": entity_id, **service_data}
        await hass.services.async_call("light", "turn_on", data, blocking=False)


class TradfriWorkaround:
    """
    IKEA Tradfri canonical mode (no transitions). Tradfri lights cannot
    transition brightness and color in parallel and ignore commands during
    color transitions, so this mode disables transitions entirely. Works with
    every Zigbee bridge.

    Off-to-on path with brightness in the patch: the optimized 3-call sequence
    avoids a visible cold-bright flash at the wrong color temperature:
      1. Snap to brightness=1 with transition=0 (light barely visible).
      2. Snap to target color temperature with transition=0.
      3. Ramp to target brightness using the user-supplied transition,
         or omit transition entirely so the HA/light default applies.

    Skipped only when the user explicitly requests transition=0 (no ramp
    desired), in which case the simpler split path is used.
    """

    workaround_type = WorkaroundType.TRADFRI

    def __init__(self, split_delay_ms: int = 50) -> None:
        self._split_delay_ms = split_delay_ms

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await self._async_apply_split(hass, entity_id, service_data, force_transition=0)

    async def async_apply_initial(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        transition_value = _coerce_transition_or_none(service_data.get("transition"))
        brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)
        if brightness_data and (transition_value is None or transition_value > 0):
            await self._async_apply_three_call_sequence(
                hass,
                entity_id,
                service_data,
                final_transition=transition_value,
            )
            return
        await self._async_apply_split(hass, entity_id, service_data, force_transition=0)

    async def _async_apply_split(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
        *,
        force_transition: int | None,
    ) -> None:
        brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)
        color_data = _filter_keys(service_data, _COLOR_KEYS)
        passthrough = _passthrough(service_data)
        if force_transition is not None:
            passthrough["transition"] = force_transition
        base = {"entity_id": entity_id, **passthrough}

        if brightness_data and color_data:
            await hass.services.async_call("light", "turn_on", {**base, **brightness_data}, blocking=False)
            await self._async_split_delay()
            await hass.services.async_call("light", "turn_on", {**base, **color_data}, blocking=False)
            return

        await hass.services.async_call(
            "light",
            "turn_on",
            {**base, **brightness_data, **color_data},
            blocking=False,
        )

    async def _async_apply_three_call_sequence(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
        *,
        final_transition: int | None,
    ) -> None:
        brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)
        color_data = _filter_keys(service_data, _COLOR_KEYS)
        passthrough_no_transition = {k: v for k, v in _passthrough(service_data).items() if k != "transition"}
        base_snap = {"entity_id": entity_id, "transition": 0, **passthrough_no_transition}

        await hass.services.async_call(
            "light",
            "turn_on",
            {**base_snap, "brightness": 1},
            blocking=False,
        )
        await self._async_split_delay()

        if color_data:
            await hass.services.async_call(
                "light",
                "turn_on",
                {**base_snap, **color_data},
                blocking=False,
            )
            await self._async_split_delay()

        final_data: dict[str, object] = {
            "entity_id": entity_id,
            **passthrough_no_transition,
            **brightness_data,
        }
        if final_transition is not None:
            final_data["transition"] = final_transition
        await hass.services.async_call("light", "turn_on", final_data, blocking=False)

    async def _async_split_delay(self) -> None:
        if self._split_delay_ms > 0:
            await asyncio.sleep(self._split_delay_ms / 1000)


class TradfriZ2MWorkaround(TradfriWorkaround):
    """
    IKEA Tradfri via Zigbee2MQTT 2.4.0+: brightness + color must be sent as
    separate sequential commands (firmware drops the color update if combined),
    but transitions remain enabled because Z2M 2.4.0 internally queues the two
    transitions correctly so the firmware limitation stays hidden.
    """

    workaround_type = WorkaroundType.TRADFRI_Z2M

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await self._async_apply_split(hass, entity_id, service_data, force_transition=None)

    async def async_apply_initial(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        transition_value = _coerce_transition_or_none(service_data.get("transition"))
        brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)
        if brightness_data and (transition_value is None or transition_value > 0):
            await self._async_apply_three_call_sequence(
                hass,
                entity_id,
                service_data,
                final_transition=transition_value,
            )
            return
        await self._async_apply_split(hass, entity_id, service_data, force_transition=None)

    async def _async_apply_three_call_sequence(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
        *,
        final_transition: int | None,
    ) -> None:
        brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)
        color_data = _filter_keys(service_data, _COLOR_KEYS)
        passthrough_no_transition = {k: v for k, v in _passthrough(service_data).items() if k != "transition"}
        base_snap = {"entity_id": entity_id, "transition": 0, **passthrough_no_transition}

        await hass.services.async_call(
            "light",
            "turn_on",
            {**base_snap, "brightness": 1},
            blocking=False,
        )
        await self._async_split_delay()

        if color_data:
            await hass.services.async_call(
                "light",
                "turn_on",
                {**base_snap, **color_data},
                blocking=False,
            )
            await self._async_split_delay()

        final_data: dict[str, object] = {
            "entity_id": entity_id,
            **passthrough_no_transition,
            **brightness_data,
        }
        if final_transition is not None:
            final_data["transition"] = final_transition
        await hass.services.async_call("light", "turn_on", final_data, blocking=False)


def _filter_keys(service_data: dict[str, object], keys: frozenset[str]) -> dict[str, object]:
    return {k: v for k, v in service_data.items() if k in keys}


def _passthrough(service_data: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in service_data.items() if k not in _BRIGHTNESS_KEYS and k not in _COLOR_KEYS}


def _coerce_transition(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    return 0


def _coerce_transition_or_none(value: object) -> int | None:
    if value is None:
        return None
    return _coerce_transition(value)


_WORKAROUND_REGISTRY: dict[WorkaroundType, type] = {
    WorkaroundType.NONE: NoWorkaround,
    WorkaroundType.TRADFRI: TradfriWorkaround,
    WorkaroundType.TRADFRI_Z2M: TradfriZ2MWorkaround,
}


def get_workaround(workaround_type: WorkaroundType, **kwargs: object) -> WorkaroundPlugin:
    cls = _WORKAROUND_REGISTRY.get(workaround_type, NoWorkaround)
    return cls(**kwargs) if kwargs and cls is not NoWorkaround else cls()
