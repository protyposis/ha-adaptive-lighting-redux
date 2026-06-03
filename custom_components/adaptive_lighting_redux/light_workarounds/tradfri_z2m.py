from __future__ import annotations

from ..const import WorkaroundType
from ._helpers import _HassLike, apply_split
from .tradfri import TradfriWorkaround


class TradfriZ2MWorkaround(TradfriWorkaround):
    """
    IKEA Tradfri via Zigbee2MQTT 2.4.0+: Z2M includes an unfreeze fix which
    prevents ignored commands during color transitions, so the workaround can be
    relaxed. It splits brightness and color into separate sequential commands though,
    to prevent the firmware limitation of unsupported parallel transitions.

    Off-to-on handling:
    Inherits the canonical Tradfri two-step turn-on (minimum-brightness color
    snap, then brightness ramp). The firmware still applies brightness instantly
    when both attributes transition together, so the same workaround applies on
    Z2M.

    Refresh (on-to-on adaptation) handling:
    Sequential split-transition fix: when both brightness and color are present,
    IKEA Tradfri firmware aborts the first transition the moment the second arrives.
    Z2M PR #9273 unfroze parallel commands but exposed this behavior.
    We split each transition to T/2 and sequence the calls with a T/2+safety delay
    so total wall time ≈ T.

    References:
    https://github.com/Koenkk/zigbee-herdsman-converters/pull/9273
    https://github.com/Koenkk/zigbee2mqtt/discussions/27325
    """

    workaround_type = WorkaroundType.TRADFRI_Z2M

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_split(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)
