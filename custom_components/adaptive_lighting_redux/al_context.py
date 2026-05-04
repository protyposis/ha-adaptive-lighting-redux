"""AL-issued HA Context tracking.

Generates real ULIDs for Context.id (HA recorder/logbook expect 26-char ULIDs)
and tracks them in a process-global, time-bounded registry so we can detect
AL-originated service calls without relying on Context.id format.
"""

from __future__ import annotations

from collections import OrderedDict
from time import monotonic
from typing import TYPE_CHECKING

from homeassistant.core import Context
from homeassistant.util.ulid import ulid_now

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_AL_CONTEXT_TRACKER_KEY = "al_context_tracker"
_AL_CONTEXT_GRACE_SECONDS = 30.0


def _get_tracker(hass: HomeAssistant) -> OrderedDict[str, float]:
    store = hass.data.setdefault(DOMAIN, {})
    tracker = store.get(_AL_CONTEXT_TRACKER_KEY)
    if tracker is None:
        tracker = OrderedDict()
        store[_AL_CONTEXT_TRACKER_KEY] = tracker
    return tracker


def _evict_expired(tracker: OrderedDict[str, float], now: float) -> None:
    while tracker:
        _oldest_id, expires_at = next(iter(tracker.items()))
        if expires_at > now:
            return
        tracker.popitem(last=False)


def make_al_context(
    hass: HomeAssistant,
    *,
    user_id: str | None = None,
    parent_id: str | None = None,
) -> Context:
    context_id = ulid_now()
    tracker = _get_tracker(hass)
    now = monotonic()
    _evict_expired(tracker, now)
    tracker[context_id] = now + _AL_CONTEXT_GRACE_SECONDS
    return Context(user_id=user_id, parent_id=parent_id, id=context_id)


def is_al_context(hass: HomeAssistant, context_id: str | None) -> bool:
    if not context_id:
        return False
    tracker = _get_tracker(hass)
    _evict_expired(tracker, monotonic())
    return context_id in tracker
