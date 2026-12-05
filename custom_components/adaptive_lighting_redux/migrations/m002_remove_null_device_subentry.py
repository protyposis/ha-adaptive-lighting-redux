"""m002: move a controller device registered without a subentry to its controller subentry."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import device_registry as dr

from ..const import SUBENTRY_TYPE_CONTROLLER
from ..device_helpers import get_controller_device
from ._types import Migration

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


async def _run(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    device_reg = dr.async_get(hass)
    device = get_controller_device(device_reg, entry.entry_id)
    if device is None or device.config_subentry_id is not None:
        return True

    controller_subentry = next(
        (s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_CONTROLLER), None
    )
    if controller_subentry is not None:
        device_reg.async_update_device(device.id, new_config_subentry_id=controller_subentry.subentry_id)
    return True


MIGRATION = Migration(
    target_minor_version=2,
    description="Remove stale None subentry association from controller device",
    run=_run,
)
