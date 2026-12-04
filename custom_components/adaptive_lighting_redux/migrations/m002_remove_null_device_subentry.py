"""m002: remove stale None subentry from controller device.

Pre-migration:
  Controller device config_entries_subentries[entry_id] = {None, controller_subentry_id}

Post-migration:
  Controller device config_entries_subentries[entry_id] = {controller_subentry_id}

Why:
  Before sensor.py was fixed to pass config_subentry_id=controller_subentry_id,
  the adaptation sensors registered the controller device without a subentry
  (None). This left a stale None in the device registry, causing HA to show the
  controller device twice — once under the controller subentry and once under
  "no subentry".
"""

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
    if device is None:
        return True

    if hasattr(dr.DeviceRegistry, "async_get_device_by_identifier"):
        if device.config_subentry_id is None:
            controller_subentry = next(
                (s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_CONTROLLER), None
            )
            if controller_subentry is not None:
                device_reg.async_update_device(device.id, new_config_subentry_id=controller_subentry.subentry_id)
        return True

    subentries = device.config_entries_subentries.get(entry.entry_id, set())
    if None not in subentries:
        return True

    device_reg.async_update_device(
        device.id,
        remove_config_entry_id=entry.entry_id,
        remove_config_subentry_id=None,
    )
    return True


MIGRATION = Migration(
    target_minor_version=2,
    description="Remove stale None subentry association from controller device",
    run=_run,
)
