from __future__ import annotations

from ..const import WorkaroundType
from ._helpers import (
    _BRIGHTNESS_KEYS,
    _COLOR_KEYS,
    _coerce_transition_or_none,
    _filter_keys,
    _HassLike,
    apply_single,
    apply_split,
    apply_two_step_turn_on,
)
from .tradfri import TradfriWorkaround


class TradfriZ2MWorkaround(TradfriWorkaround):
    """
    IKEA Tradfri via Zigbee2MQTT 2.4.0+: Z2M includes an unfreeze fix which
    prevents ignored commands during color transitions, so the workaround can be
    relaxed. It splits brightness and color into separate sequential commands though,
    to prevent the firmware limitation of unsupported parallel transitions.

    Off-to-on handling:
    Off-to-on path with brightness and color in the patch uses the same two-step
    sequence as canonical Tradfri (turn on at minimum brightness with the target
    color, then ramp brightness) — the firmware still applies brightness
    instantly when both attributes transition together, so the same workaround
    applies on Z2M.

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

        brightness_data = _filter_keys(service_data, _BRIGHTNESS_KEYS)
        color_data = _filter_keys(service_data, _COLOR_KEYS)

        if brightness_data and color_data:
            await apply_two_step_turn_on(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)
            return

        await apply_split(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_split(hass, entity_id, service_data, split_delay_ms=self._split_delay_ms)
