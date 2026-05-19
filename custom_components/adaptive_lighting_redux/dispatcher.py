"""
Internal synchronous event dispatcher for AL controller ↔ light communication.

Keeps HA's hass.bus out of the hot path. All events are dispatched in the
same asyncio task that fires them — no queuing, no re-ordering.

Subscribers receive a strongly-typed event dataclass. The dispatcher copies
the subscriber list before iterating so that handlers may safely add or remove
subscriptions during dispatch.
"""

from __future__ import annotations

import contextlib
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypeVar

from .daylight_control import DaylightWindow
from .sun_tracker import AdaptiveValues, SolarEvents

# ── Event types ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ControllerTick:
    """Fired once per interval by the controller timer."""

    now: datetime
    solar_events: SolarEvents | None
    transition: int
    sun_position: float | None
    sun_elevation_deg: float
    daylight_window_real: DaylightWindow | None
    daylight_window_user: DaylightWindow | None
    shared_adaptive_values: AdaptiveValues | None = None


@dataclass(frozen=True)
class LightStateChanged:
    """Fired when HA reports a state change for a managed light."""

    entity_id: str
    new_state: str | None
    old_state: str | None
    attributes: dict[str, Any]


@dataclass(frozen=True)
class ManualServiceCall:
    """Fired when a non-AL light.turn_on is detected."""

    entity_id: str
    context_id: str
    has_brightness: bool
    has_color: bool
    light_was_on: bool


@dataclass(frozen=True)
class SleepModeChanged:
    """Fired when sleep mode is toggled for a specific light."""

    entity_id: str
    enabled: bool


@dataclass(frozen=True)
class ConfigUpdated:
    """Fired when a light subentry's config is reloaded."""

    entity_id: str


@dataclass(frozen=True)
class ControllerConfigUpdated:
    """Fired when controller-level options are reloaded."""


@dataclass(frozen=True)
class SolarEventsRefreshed:
    """Fired after solar events and daylight window are recomputed for the current day."""

    solar_events: SolarEvents | None
    daylight_window_real: DaylightWindow | None
    daylight_window_user: DaylightWindow | None


@dataclass(frozen=True)
class ExternalTurnOnDetected:
    """Fired on off→on for a managed light when the originating context is not AL."""

    entity_id: str
    attributes: dict[str, Any]
    context_id: str


ALEvent = (
    ControllerTick
    | LightStateChanged
    | ManualServiceCall
    | SleepModeChanged
    | ConfigUpdated
    | ControllerConfigUpdated
    | SolarEventsRefreshed
    | ExternalTurnOnDetected
)

_E = TypeVar("_E", bound=ALEvent)


# ── Dispatcher ────────────────────────────────────────────────────────────────


class ALDispatcher:
    """
    Tiny synchronous in-process event bus for AL internal events.

    Each event type maps to a list of callbacks. Dispatch is synchronous
    and ordered; callbacks are called in registration order.
    """

    def __init__(self) -> None:
        # Two parallel maps: live mutable lists for subscribe/unsubscribe (rare),
        # and immutable tuple snapshots that dispatch iterates without copying.
        # Snapshot is rebuilt on every subscribe/unsubscribe — that path is rare
        # (entity setup/teardown). Dispatch is the hot path and must be O(listeners)
        # with zero per-event allocation.
        self._listeners: defaultdict[type, list[Callable[[Any], None]]] = defaultdict(list)
        self._snapshots: dict[type, tuple[Callable[[Any], None], ...]] = {}

    def subscribe(self, event_type: type[_E], callback: Callable[[_E], None]) -> Callable[[], None]:
        """
        Register a callback for the given event type.

        Returns an unsubscribe callable.
        """
        self._listeners[event_type].append(callback)
        self._snapshots[event_type] = tuple(self._listeners[event_type])

        def _unsub() -> None:
            with contextlib.suppress(ValueError):
                self._listeners[event_type].remove(callback)
                self._snapshots[event_type] = tuple(self._listeners[event_type])

        return _unsub

    def dispatch(self, event: ALEvent) -> None:
        """Fire an event synchronously to all registered listeners."""
        for listener in self._snapshots.get(type(event), ()):
            listener(event)

    def clear(self) -> None:
        """Remove all subscriptions (called on controller unload)."""
        self._listeners.clear()
        self._snapshots.clear()
