"""ALX-issued HA Context tracking.

Generates real ULIDs for Context.id (HA recorder/logbook expect 26-char ULIDs)
and tracks them in a process-global, time-bounded registry so we can detect
ALX-originated service calls without relying on Context.id format.
"""

from __future__ import annotations

from collections import OrderedDict
from time import monotonic
from typing import TYPE_CHECKING, cast

from homeassistant.core import Context

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_CONTEXT_TRACKER_KEY = "context_tracker"
_CONTEXT_GRACE_SECONDS = 30.0


def _get_tracker(hass: HomeAssistant) -> OrderedDict[str, float]:
    store = hass.data.setdefault(DOMAIN, {})
    tracker = cast("OrderedDict[str, float] | None", store.get(_CONTEXT_TRACKER_KEY))
    if tracker is None:
        tracker = OrderedDict()
        store[_CONTEXT_TRACKER_KEY] = tracker
    return tracker


def _evict_expired(tracker: OrderedDict[str, float], now: float) -> None:
    while tracker:
        _oldest_id, expires_at = next(iter(tracker.items()))
        if expires_at > now:
            return
        tracker.popitem(last=False)


def make_alx_context(
    hass: HomeAssistant,
    *,
    user_id: str | None = None,
    parent_id: str | None = None,
) -> Context:
    context = Context(user_id=user_id, parent_id=parent_id)
    tracker = _get_tracker(hass)
    now = monotonic()
    _evict_expired(tracker, now)
    tracker[context.id] = now + _CONTEXT_GRACE_SECONDS
    return context


def is_alx_context(hass: HomeAssistant, context_id: str | None) -> bool:
    if not context_id:
        return False
    tracker = _get_tracker(hass)
    _evict_expired(tracker, monotonic())
    return context_id in tracker
