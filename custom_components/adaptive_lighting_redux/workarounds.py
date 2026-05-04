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

    device = dr.async_get(hass).async_get(entity_entry.device_id)
    if device is None:
        return WorkaroundType.NONE

    manufacturer = (device.manufacturer or "").lower()
    model = (device.model or "").lower()
    combined = f"{manufacturer} {model}"

    if "ikea" in combined and "tradfri" in combined:
        return WorkaroundType.TRADFRI

    return WorkaroundType.NONE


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
    IKEA Tradfri: brightness + color must be sent as separate sequential commands
    (gateway has can_combine_commands=False; combined calls silently drop color).

    Off-to-on path with user transition > 0 and brightness in the patch: the
    optimized 3-call sequence avoids a visible cold-bright flash at the wrong
    color temperature:
      1. Snap to brightness=1 with transition=0 (light barely visible).
      2. Snap to target color temperature with transition=0.
      3. Transition to target brightness over the user-supplied transition.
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
        await self._async_apply_split(hass, entity_id, service_data, force_transition=None)

    async def async_apply_initial(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        transition_value = _coerce_transition(service_data.get("transition"))
        brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)
        if transition_value > 0 and brightness_data:
            await self._async_apply_three_call_sequence(
                hass,
                entity_id,
                service_data,
                final_transition=transition_value,
            )
            return
        await self._async_apply_split(hass, entity_id, service_data, force_transition=None)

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
        final_transition: int,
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

        final_data = {
            "entity_id": entity_id,
            "transition": final_transition,
            **passthrough_no_transition,
            **brightness_data,
        }
        await hass.services.async_call("light", "turn_on", final_data, blocking=False)

    async def _async_split_delay(self) -> None:
        if self._split_delay_ms > 0:
            await asyncio.sleep(self._split_delay_ms / 1000)


class TradfriNoTransitionWorkaround(TradfriWorkaround):
    workaround_type = WorkaroundType.TRADFRI_NO_TRANSITION

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await self._async_apply_split(hass, entity_id, service_data, force_transition=0)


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


_WORKAROUND_REGISTRY: dict[WorkaroundType, type] = {
    WorkaroundType.NONE: NoWorkaround,
    WorkaroundType.TRADFRI: TradfriWorkaround,
    WorkaroundType.TRADFRI_NO_TRANSITION: TradfriNoTransitionWorkaround,
}


def get_workaround(workaround_type: WorkaroundType, **kwargs: object) -> WorkaroundPlugin:
    cls = _WORKAROUND_REGISTRY.get(workaround_type, NoWorkaround)
    return cls(**kwargs) if kwargs and cls is not NoWorkaround else cls()
