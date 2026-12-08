"""Track ALX-issued and intercepted turn-on contexts.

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
type _ContextKey = str | tuple[str, str]


def _get_tracker(hass: HomeAssistant) -> OrderedDict[_ContextKey, float]:
    store = hass.data.setdefault(DOMAIN, {})
    tracker = cast("OrderedDict[_ContextKey, float] | None", store.get(_CONTEXT_TRACKER_KEY))
    if tracker is None:
        tracker = OrderedDict()
        store[_CONTEXT_TRACKER_KEY] = tracker
    return tracker


def _evict_expired(tracker: OrderedDict[_ContextKey, float], now: float) -> None:
    while tracker:
        _oldest_id, expires_at = next(iter(tracker.items()))
        if expires_at > now:
            return
        tracker.popitem(last=False)


def _track_context(hass: HomeAssistant, key: _ContextKey) -> None:
    tracker = _get_tracker(hass)
    now = monotonic()
    _evict_expired(tracker, now)
    tracker[key] = now + _CONTEXT_GRACE_SECONDS
    tracker.move_to_end(key)


def make_alx_context(
    hass: HomeAssistant,
    *,
    user_id: str | None = None,
    parent_id: str | None = None,
) -> Context:
    context = Context(user_id=user_id, parent_id=parent_id)
    _track_context(hass, context.id)
    return context


def is_alx_context(hass: HomeAssistant, context_id: str | None) -> bool:
    if not context_id:
        return False
    tracker = _get_tracker(hass)
    _evict_expired(tracker, monotonic())
    return context_id in tracker


def track_intercepted_turn_on(hass: HomeAssistant, context_id: str, entity_id: str) -> None:
    """Track one patched turn-on without marking the caller's context as ALX-issued."""
    if context_id:
        _track_context(hass, (context_id, entity_id))


def consume_intercepted_turn_on(hass: HomeAssistant, context_id: str, entity_id: str) -> bool:
    """Match the first off-to-on report for this call and light."""
    tracker = _get_tracker(hass)
    _evict_expired(tracker, monotonic())
    return tracker.pop((context_id, entity_id), None) is not None
