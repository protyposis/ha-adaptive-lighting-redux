"""m001: unify unique_id prefixes.

Pre-migration:
  ControllerSwitch  unique_id = f"alx_controller_{entry.title}"
  SleepModeSwitch   unique_id = f"alx_sleep_mode_{entry.title}"

Post-migration:
  ControllerSwitch  unique_id = f"{entry.entry_id}_controller"
  SleepModeSwitch   unique_id = f"{entry.entry_id}_sleep_mode"

Why:
  - Drop the `alx_` prefix everywhere for consistency with the rest of the
    integration's unique_ids.
  - Fix a latent bug where renaming the controller in the UI would change
    `entry.title` and silently invalidate the unique_id, orphaning the
    entity.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import entity_registry as er

from ..const import DOMAIN
from ._types import Migration

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


_RENAMES: tuple[tuple[str, str], ...] = (
    # (legacy_unique_id_template, new_suffix)
    ("alx_controller_{title}", "controller"),
    ("alx_sleep_mode_{title}", "sleep_mode"),
)


async def _run(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    registry = er.async_get(hass)
    for legacy_template, new_suffix in _RENAMES:
        legacy_uid = legacy_template.format(title=entry.title)
        new_uid = f"{entry.entry_id}_{new_suffix}"
        entity_id = registry.async_get_entity_id("switch", DOMAIN, legacy_uid)
        if entity_id is None:
            continue
        # Skip if a registry entry with the new uid already exists (idempotency).
        if registry.async_get_entity_id("switch", DOMAIN, new_uid) is not None:
            continue
        registry.async_update_entity(entity_id, new_unique_id=new_uid)
    return True


MIGRATION = Migration(
    target_minor_version=1,
    description="Unify switch unique_id prefixes (drop alx_ legacy form)",
    run=_run,
)
