from __future__ import annotations

from collections.abc import Mapping

from ..const import WorkaroundType
from ._helpers import _HassLike, apply_single


class NoWorkaround:
    workaround_type = WorkaroundType.NONE

    def refresh_requires_rewrite(self, service_data: Mapping[str, object], transition: float | None) -> bool:
        return False

    async def async_apply_initial(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_single(hass, entity_id, service_data)

    async def async_apply_refresh(
        self,
        hass: _HassLike,
        entity_id: str,
        service_data: dict[str, object],
    ) -> None:
        await apply_single(hass, entity_id, service_data)
