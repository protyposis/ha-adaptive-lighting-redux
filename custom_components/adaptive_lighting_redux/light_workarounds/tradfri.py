from __future__ import annotations

from ..const import WorkaroundType
from ._helpers import (
    _coerce_transition_or_none,
    _HassLike,
    apply_single,
    apply_three_call_sequence,
)


class TradfriWorkaround:
    """
    IKEA Tradfri canonical mode (no transitions). Tradfri lights cannot
    transition brightness and color in parallel (color jumps without transition),
    and they ignore commands during color transitions, so this mode avoids
    color transitions. Works with every Zigbee bridge.

    Off-to-on path with brightness and color in the patch: the optimized
    3-call sequence avoids a visible wrong color temperature:
      1. Snap to brightness=1 with transition=0 (light barely visible).
      2. Snap to target color temperature with transition=0.
      3. Ramp to target brightness using the user-supplied transition,
         or omit transition entirely so the HA/light default applies.

    Skipped only when the user explicitly requests transition=0 (no ramp
    desired), in which case brightness and color are set with one call.
    """

    workaround_type = WorkaroundType.TRADFRI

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

        await apply_three_call_sequence(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_single(hass, entity_id, service_data, force_transition=0)
