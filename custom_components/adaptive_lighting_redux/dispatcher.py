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
from enum import StrEnum
from typing import TypeVar, cast

from .clock import AdaptationClock
from .daylight_control import DaylightWindow
from .sun_tracker import AdaptiveValues, SolarEvents

# ── Event types ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ControllerTick:
    """Evaluate lights using the given clock, or the normal clock by default."""

    now: datetime
    adaptation_time: datetime
    solar_events: SolarEvents | None
    transition: int
    sun_position: float | None
    sun_elevation_deg: float
    daylight_window_user: DaylightWindow | None
    clock_override: AdaptationClock | None = None
    sleep_mode_override: bool | None = None


@dataclass(frozen=True)
class LightStateChanged:
    """Fired when HA reports a state change for a managed light."""

    entity_id: str


@dataclass(frozen=True)
class SleepModeChanged:
    """Fired when sleep mode is toggled for a specific light."""

    entity_id: str
    enabled: bool


@dataclass(frozen=True)
class ConfigUpdated:
    """Fired when a light subentry's config is reloaded."""

    entity_id: str


@dataclass(frozen=True, slots=True)
class ScheduleOverrideChanged:
    """Fired when a light's schedule override changes."""

    entity_id: str


@dataclass(frozen=True)
class ControllerConfigUpdated:
    """Fired when controller-level options are reloaded."""


@dataclass(frozen=True)
class ExternalTurnOnDetected:
    """Fired on off→on for a managed light when the originating context is not AL."""

    entity_id: str
    attributes: dict[str, object]
    context_id: str


class ManualTransition(StrEnum):
    ACTIVATED = "activated"
    RESET = "reset"
    REFRESH = "refresh"


@dataclass(frozen=True)
class ManualStateChanged:
    """Fired when a managed light's manual-control flags change."""

    entity_id: str
    transition: ManualTransition


@dataclass(frozen=True)
class ControllerEnabledChanged:
    """Fired when a controller-level or per-light enable switch is toggled."""


@dataclass(frozen=True)
class ControllerSuspensionChanged:
    """Fired when the controller enters or leaves the suspended state."""

    entity_id: str  # controller config entry id (mirrors ControllerEnabledChanged convention)
    suspended: bool


@dataclass(frozen=True)
class AdaptiveValuesUpdated:
    """Fired when controller-level adaptive values are recomputed."""

    entity_id: str
    adaptive_values: AdaptiveValues


DispatcherEvent = (
    ControllerTick
    | LightStateChanged
    | SleepModeChanged
    | ConfigUpdated
    | ScheduleOverrideChanged
    | ControllerConfigUpdated
    | ExternalTurnOnDetected
    | ManualStateChanged
    | ControllerEnabledChanged
    | ControllerSuspensionChanged
    | AdaptiveValuesUpdated
)

_E = TypeVar("_E", bound=DispatcherEvent)


# ── Dispatcher ────────────────────────────────────────────────────────────────


class Dispatcher:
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
        self._listeners: defaultdict[type[object], list[Callable[[DispatcherEvent], None]]] = defaultdict(list)
        self._snapshots: dict[type[object], tuple[Callable[[DispatcherEvent], None], ...]] = {}

    def subscribe(self, event_type: type[_E], callback: Callable[[_E], None]) -> Callable[[], None]:
        """
        Register a callback for the given event type.

        Returns an unsubscribe callable.
        """
        # Dispatch only invokes this listener for its registered event type.
        listener = cast("Callable[[DispatcherEvent], None]", callback)
        self._listeners[event_type].append(listener)
        self._snapshots[event_type] = tuple(self._listeners[event_type])

        def _unsub() -> None:
            with contextlib.suppress(ValueError):
                self._listeners[event_type].remove(listener)
                self._snapshots[event_type] = tuple(self._listeners[event_type])

        return _unsub

    def subscribe_schedule_override_changed(
        self, callback: Callable[[ScheduleOverrideChanged], None]
    ) -> Callable[[], None]:
        return self.subscribe(ScheduleOverrideChanged, callback)

    def publish_schedule_override_changed(self, event: ScheduleOverrideChanged) -> None:
        self.dispatch(event)

    def dispatch(self, event: DispatcherEvent) -> None:
        """Fire an event synchronously to all registered listeners."""
        for listener in self._snapshots.get(type(event), ()):
            listener(event)

    def clear(self) -> None:
        """Remove all subscriptions (called on controller unload)."""
        self._listeners.clear()
        self._snapshots.clear()
