from __future__ import annotations

from collections.abc import Mapping

from ..const import WorkaroundType
from ._helpers import (
    _coerce_transition_or_none,
    _HassLike,
    apply_single,
    apply_split,
)


class TradfriWorkaround:
    """
    IKEA Tradfri canonical mode. Tradfri lights cannot transition brightness
    and color in parallel — when a single command transitions both, the light
    switches brightness instantly and only transitions the color (which is
    already an optimization built into Zigbee bridges to work around firmware
    limitations). They also ignore commands during color transitions.
    This mode works with every Zigbee bridge.

    Off-to-on handling:
    Off-to-on path with both brightness and color in the patch uses the split
    sequence in `apply_split` — brightness and color are sent as two sequential
    `light.turn_on` calls, each with half the requested transition and a small
    safety delay between them, so total wall time stays approximately equal to
    the requested transition. This avoids the parallel-transition bug on bulbs
    where the two-step minimum-brightness precursor does not work correctly.

    The split sequence is skipped when only brightness or only color is present,
    or when the user explicitly requests transition=0 (no ramp desired), in
    which case a single `light.turn_on` call is issued.

    Refresh (on-to-on adaptation) handling:
    Adaptations for lights already on are applied instantly with transition=0
    to avoid ignored commands during color transitions. This requires a short
    refresh rate to avoid visible stepping when the color or brightness is changing.

    References:
    https://github.com/basnijholt/adaptive-lighting/pull/614
    https://github.com/Koenkk/zigbee2mqtt/issues/1810
    https://github.com/Koenkk/zigbee-herdsman-converters/blob/4d531ed7a510d26e9b52ab09b6e000eca27e2ff2/src/lib/utils.ts#L441-L451
    """

    workaround_type = WorkaroundType.TRADFRI

    def __init__(
        self,
        *,
        split_delay_ms: int = 50,
        hass: _HassLike | None = None,
        entity_id: str | None = None,
    ) -> None:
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

        await apply_split(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)

    def refresh_requires_rewrite(self, service_data: Mapping[str, object], transition: float | None) -> bool:
        return transition != 0

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_single(hass, entity_id, service_data, force_transition=0)
