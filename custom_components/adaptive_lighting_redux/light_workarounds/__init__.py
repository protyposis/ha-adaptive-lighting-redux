from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from ..const import WorkaroundType
from ._helpers import (
    _BRIGHTNESS_KEYS,
    _COLOR_KEYS,
    _coerce_transition,
    _coerce_transition_or_none,
    _filter_keys,
    _HassLike,
    _is_connected_via_zigbee2mqtt,
    _passthrough,
    _ServicesLike,
    apply_single,
    apply_split,
    apply_two_step_turn_on,
    should_split_transition,
)
from .kajplats import KajplatsWorkaround
from .none import NoWorkaround
from .tradfri import TradfriWorkaround
from .tradfri_z2m import TradfriZ2MWorkaround

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


@runtime_checkable
class WorkaroundPlugin(Protocol):
    workaround_type: WorkaroundType

    async def async_apply_initial(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        """Apply adaptive values at the off-to-on transition (intercepted
        `light.turn_on`). The patch includes adaptive brightness/color plus any
        user-supplied transition; implementations may split it into multiple
        Zigbee commands to work around firmware quirks."""
        ...

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        """Apply adaptive values to an already-on light (periodic on-to-on
        adaptation). Called from the controller tick; the patch reflects the
        latest sun position. Implementations may strip or split the transition
        to avoid firmware-specific glitches."""
        ...


_WORKAROUND_REGISTRY: dict[WorkaroundType, type[WorkaroundPlugin]] = {
    WorkaroundType.NONE: NoWorkaround,
    WorkaroundType.TRADFRI: TradfriWorkaround,
    WorkaroundType.TRADFRI_Z2M: TradfriZ2MWorkaround,
    WorkaroundType.KAJPLATS: KajplatsWorkaround,
}


def get_workaround(workaround_type: WorkaroundType, **kwargs: object) -> WorkaroundPlugin:
    cls = _WORKAROUND_REGISTRY.get(workaround_type, NoWorkaround)
    return cls(**kwargs) if kwargs and cls is not NoWorkaround else cls()


def refresh_requires_rewrite(
    workaround_type: WorkaroundType, service_data: Mapping[str, object], transition: float | None
) -> bool:
    """Whether the configured workaround would change an already-on command."""
    if workaround_type == WorkaroundType.NONE:
        return False
    if workaround_type == WorkaroundType.TRADFRI:
        return transition != 0
    if workaround_type in (WorkaroundType.TRADFRI_Z2M, WorkaroundType.KAJPLATS):
        return transition is not None and should_split_transition(service_data, transition)
    return True


def resolve_workaround_type(hass: HomeAssistant, entity_id: str) -> WorkaroundType:
    entity_entry = er.async_get(hass).async_get(entity_id)
    if entity_entry is None or entity_entry.device_id is None:
        return WorkaroundType.NONE

    device_reg = dr.async_get(hass)
    device = device_reg.async_get(entity_entry.device_id)
    if not isinstance(device, dr.DeviceEntry):
        return WorkaroundType.NONE

    manufacturer = (device.manufacturer or "").lower()
    model = (device.model or "").lower()
    combined = f"{manufacturer} {model}"

    if "ikea" not in combined:
        return WorkaroundType.NONE

    if "kajplats" in model:
        return WorkaroundType.KAJPLATS

    if "tradfri" in model:
        if _is_connected_via_zigbee2mqtt(device_reg, device):
            return WorkaroundType.TRADFRI_Z2M
        return WorkaroundType.TRADFRI

    return WorkaroundType.NONE


__all__ = [
    "_BRIGHTNESS_KEYS",
    "_COLOR_KEYS",
    "KajplatsWorkaround",
    "NoWorkaround",
    "TradfriWorkaround",
    "TradfriZ2MWorkaround",
    "WorkaroundPlugin",
    "_HassLike",
    "_ServicesLike",
    "_coerce_transition",
    "_coerce_transition_or_none",
    "_filter_keys",
    "_is_connected_via_zigbee2mqtt",
    "_passthrough",
    "apply_single",
    "apply_split",
    "apply_two_step_turn_on",
    "get_workaround",
    "refresh_requires_rewrite",
    "resolve_workaround_type",
]
