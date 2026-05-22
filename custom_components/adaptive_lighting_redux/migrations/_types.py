"""Shared types for the migrations package."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


class Migration:
    """A single config-entry migration.

    Each migration module instantiates one of these as a module-level
    `MIGRATION` constant and the registry in `__init__.py` collects them.
    """

    __slots__ = ("description", "run", "target_minor_version")

    def __init__(
        self,
        target_minor_version: int,
        description: str,
        run: Callable[[HomeAssistant, ConfigEntry], Awaitable[bool]],
    ) -> None:
        self.target_minor_version = target_minor_version
        self.description = description
        self.run = run
