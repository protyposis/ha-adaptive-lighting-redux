"""Config-entry migration runner.

Each migration is a self-contained module under this package exposing a
single module-level constant:

    MIGRATION: Migration  # see ._types

Migrations run in order. To retire one once it is no longer needed
(e.g. the supported install base has all moved past it), delete the
module file AND remove its import + `_MIGRATIONS` tuple entry below.
No other code changes required.

The major `VERSION` is bumped manually in `config_flow.py` only for
breaking schema changes that cannot be handled by a minor migration.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ._types import Migration
from .m001_unique_id_prefix import MIGRATION as M001
from .m002_remove_null_device_subentry import MIGRATION as M002

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


# Ordered list of migrations. Append new ones; delete obsolete ones.
_MIGRATIONS: tuple[Migration, ...] = (M001, M002)


async def async_apply_migrations(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Run all migrations whose target minor_version is greater than the entry's."""
    current_minor = entry.minor_version
    for migration in _MIGRATIONS:
        if migration.target_minor_version <= current_minor:
            continue
        _LOGGER.info(
            "Migrating entry %s to minor_version %d: %s",
            entry.entry_id,
            migration.target_minor_version,
            migration.description,
        )
        ok = await migration.run(hass, entry)
        if not ok:
            _LOGGER.error(
                "Migration to minor_version %d failed for entry %s",
                migration.target_minor_version,
                entry.entry_id,
            )
            return False
        hass.config_entries.async_update_entry(entry, minor_version=migration.target_minor_version)
        current_minor = migration.target_minor_version
    return True
