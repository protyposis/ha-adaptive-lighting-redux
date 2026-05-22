"""Tiny tz conversion helpers with naive-datetime guards.

UTC-internal / local-edge convention: every datetime inside the integration
is UTC unless it explicitly crosses a user-visible boundary (UI input, log
output, wall-clock comparisons with user-configured times). The two helpers
below convert any aware datetime to UTC or local, refusing naive inputs to
keep tz bugs from silently propagating.

Variable suffix convention: arithmetic / comparison sites that mix UTC and
local instants use ``_utc`` / ``_local`` suffixes on local names so the
reader can audit tz correctness at the call site.

No HA imports. Pure module.
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo


def to_utc(dt: datetime) -> datetime:
    """Convert an aware datetime to UTC.

    Raises ``ValueError`` on naive datetimes (no tzinfo). Differs from
    ``homeassistant.util.dt.as_utc`` which silently assumes local tz for
    naive inputs.
    """
    if dt.tzinfo is None:
        msg = f"to_utc requires an aware datetime, got naive: {dt!r}"
        raise ValueError(msg)
    return dt.astimezone(UTC)


def to_local(dt: datetime, tz: ZoneInfo) -> datetime:
    """Convert an aware datetime to *tz*. Raises on naive inputs."""
    if dt.tzinfo is None:
        msg = f"to_local requires an aware datetime, got naive: {dt!r}"
        raise ValueError(msg)
    return dt.astimezone(tz)
