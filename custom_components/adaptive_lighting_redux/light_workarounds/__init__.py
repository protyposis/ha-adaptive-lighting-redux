from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Protocol, runtime_checkable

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
    apply_three_call_sequence,
)
from .none import NoWorkaround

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
    ) -> None: ...

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None: ...


_WORKAROUND_REGISTRY: dict[WorkaroundType, type[WorkaroundPlugin]] = {
    WorkaroundType.NONE: NoWorkaround,
}


def get_workaround(workaround_type: WorkaroundType, **kwargs: object) -> WorkaroundPlugin:
    cls = _WORKAROUND_REGISTRY.get(workaround_type, NoWorkaround)
    return cls(**kwargs) if kwargs and cls is not NoWorkaround else cls()


def resolve_workaround_type(hass: HomeAssistant, entity_id: str) -> WorkaroundType:
    return WorkaroundType.NONE


__all__ = [
    "_BRIGHTNESS_KEYS",
    "_COLOR_KEYS",
    "NoWorkaround",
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
    "apply_three_call_sequence",
    "get_workaround",
    "resolve_workaround_type",
]
