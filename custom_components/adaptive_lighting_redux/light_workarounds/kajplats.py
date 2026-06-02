from __future__ import annotations

from ..const import WorkaroundType
from ._helpers import (
    _COLOR_KEYS,
    _coerce_transition_or_none,
    _filter_keys,
    _HassLike,
    apply_single,
    apply_split,
)


class KajplatsWorkaround:
    """
    IKEA Kajplats LED bulbs (e.g. LED2408G10) exhibit a reproducible firmware bug
    where a turn-on transition that changes both color and brightness leaves the color
    stuck on the previous value while reporting the new color as applied. Initial turn-on
    starts the brightness ramp first, then overlays the target color with transition=0
    while that ramp is ongoing. Refresh uses the same sequential split as Tradfri-Z2M
    to avoid parallel-transition aborts.

    Reference: https://github.com/Koenkk/zigbee2mqtt/discussions/27325#discussioncomment-15506600
    """

    workaround_type = WorkaroundType.KAJPLATS

    def __init__(self, *, split_delay_ms: int = 50) -> None:
        self._split_delay_ms = split_delay_ms

    async def async_apply_initial(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        transition_value = _coerce_transition_or_none(service_data.get("transition"))
        instant_change = transition_value == 0

        if instant_change:
            await apply_single(hass, entity_id, service_data)
            return

        color_data = _filter_keys(service_data, _COLOR_KEYS)
        non_color_data = {k: v for k, v in service_data.items() if k not in _COLOR_KEYS}

        await hass.services.async_call("light", "turn_on", {"entity_id": entity_id, **non_color_data}, blocking=False)
        if color_data:
            await hass.services.async_call(
                "light",
                "turn_on",
                {"entity_id": entity_id, "transition": 0, **color_data},
                blocking=False,
            )

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_split(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)
