"""Use the schema implementation provided by the running Home Assistant."""

from typing import TYPE_CHECKING

# Modern Core aliases voluptuous to probatio at startup; older Core uses voluptuous.
if TYPE_CHECKING:
    import probatio as vol
else:
    import voluptuous as vol

__all__ = ["vol"]
