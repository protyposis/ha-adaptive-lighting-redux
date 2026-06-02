from __future__ import annotations

from ..const import WorkaroundType
from ._helpers import (
    _coerce_transition_or_none,
    _HassLike,
    apply_single,
    apply_split,
    apply_three_call_sequence,
)


class KajplatsWorkaround:
    """
    IKEA Kajplats LED bulbs (e.g. LED2408G10) exhibit a reproducible firmware bug
    where a turn-on transition that changes both color and brightness leaves the color
    stuck on the previous value while reporting the new color as applied. The three-call
    sequence (snap brightness to 1, snap color with transition=0, then ramp brightness
    with the requested transition) forces the color to settle before the brightness ramp.
    Refresh uses the same sequential split as Tradfri-Z2M to avoid parallel-transition
    aborts.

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

        if transition_value == 0:
            await apply_single(hass, entity_id, service_data)
            return

        await apply_three_call_sequence(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_split(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)
