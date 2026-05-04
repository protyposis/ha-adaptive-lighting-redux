"""
ManualControlTracker: per-light manual override state machine.

Core design:
- Every light has independent ManualState (brightness_manual, color_manual).
- Detection: when a light.turn_on arrives, we ask the injected `is_al_context`
  predicate whether the context_id was issued by AL. If not, it may be a manual
  change.
- AdaptMode controls how we respond:
    ADAPT_ALL:         always adapt (ignore manual state)
    ADAPT_UNSPECIFIED: adapt only attrs not marked manual
    ADAPT_NONE:        never adapt
- Manual state can be reset: via service call, on next AL adaptation, or by timer.

This module is pure Python — no HA imports. The coordinator handles HA subscriptions
and calls into this tracker.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from .const import AdaptMode

# ── Data classes ──────────────────────────────────────────────────────────────


@dataclass
class ManualState:
    """Manual control state for a single light entity."""

    brightness_manual: bool = False
    color_manual: bool = False
    last_manual_at: datetime | None = None

    @property
    def any_manual(self) -> bool:
        return self.brightness_manual or self.color_manual

    @property
    def all_manual(self) -> bool:
        return self.brightness_manual and self.color_manual

    def reset(self) -> None:
        self.brightness_manual = False
        self.color_manual = False
        self.last_manual_at = None

    def mark(self, brightness: bool = False, color: bool = False) -> None:
        """Mark brightness and/or color as manually controlled."""
        if brightness:
            self.brightness_manual = True
        if color:
            self.color_manual = True
        if brightness or color:
            self.last_manual_at = datetime.now(tz=UTC)


@dataclass
class ServiceCallInfo:
    """Information extracted from a light.turn_on service call."""

    context_id: str
    entity_id: str
    has_brightness: bool  # call included brightness/brightness_pct
    has_color: bool  # call included color_temp / hs_color / rgb_color / etc.
    light_was_on: bool  # was the light already on before this call?


# ── Tracker ───────────────────────────────────────────────────────────────────


class ManualControlTracker:
    """
    Tracks manual control state for all lights managed by one AL controller.

    Thread safety: designed for asyncio single-thread; no locking needed.
    """

    def __init__(self, is_al_context: Callable[[str], bool] = lambda _id: False) -> None:
        self._states: dict[str, ManualState] = {}
        self._is_al_context = is_al_context

    # ── State access ──────────────────────────────────────────────────────────

    def get_state(self, entity_id: str) -> ManualState:
        """Get (or create) ManualState for a light."""
        if entity_id not in self._states:
            self._states[entity_id] = ManualState()
        return self._states[entity_id]

    def reset(self, entity_id: str) -> None:
        """Fully reset manual state for a light (AL took control)."""
        self.get_state(entity_id).reset()

    def reset_all(self) -> None:
        """Reset all tracked lights."""
        for state in self._states.values():
            state.reset()

    def mark(self, entity_id: str, brightness: bool = False, color: bool = False) -> None:
        """Externally mark a light as manually controlled."""
        self.get_state(entity_id).mark(brightness=brightness, color=color)

    # ── Detection ─────────────────────────────────────────────────────────────

    def is_al_context(self, context_id: str) -> bool:
        return self._is_al_context(context_id)

    def process_service_call(
        self,
        call: ServiceCallInfo,
        adapt_mode: AdaptMode,
    ) -> None:
        """
        Process an incoming light.turn_on call and update manual state.

        Rules:
        - If context is from AL: reset manual state (AL is taking control).
        - If context is NOT from AL and light was already on:
            - Mark brightness as manual if call included brightness.
            - Mark color as manual if call included color attrs.
        - If light was off (bare turn-on) and context is not AL:
            - In ADAPT_UNSPECIFIED mode: mark only what was explicitly set.
            - In ADAPT_ALL: don't mark anything (AL will override on next cycle).
            - In ADAPT_NONE: mark everything (nothing will be adapted).
        """
        state = self.get_state(call.entity_id)

        if self.is_al_context(call.context_id):
            # AL is making this call — reset manual flags
            state.reset()
            return

        if call.light_was_on:
            # Light was on and a non-AL call came in — mark what changed
            state.mark(brightness=call.has_brightness, color=call.has_color)
        else:
            # Light was off — bare turn-on from non-AL source
            if adapt_mode == AdaptMode.ADAPT_NONE:
                state.mark(brightness=True, color=True)
            elif adapt_mode == AdaptMode.ADAPT_UNSPECIFIED:
                state.mark(brightness=call.has_brightness, color=call.has_color)
            # ADAPT_ALL: don't mark anything, AL will override

    # ── Adaptation decision ───────────────────────────────────────────────────

    def should_adapt_brightness(self, entity_id: str, adapt_mode: AdaptMode) -> bool:
        """Return True if AL should adapt brightness for this light."""
        if adapt_mode == AdaptMode.ADAPT_NONE:
            return False
        if adapt_mode == AdaptMode.ADAPT_ALL:
            return True
        # ADAPT_UNSPECIFIED: adapt only if not manually set
        return not self.get_state(entity_id).brightness_manual

    def should_adapt_color(self, entity_id: str, adapt_mode: AdaptMode) -> bool:
        """Return True if AL should adapt color for this light."""
        if adapt_mode == AdaptMode.ADAPT_NONE:
            return False
        if adapt_mode == AdaptMode.ADAPT_ALL:
            return True
        return not self.get_state(entity_id).color_manual

    def auto_reset_if_expired(self, entity_id: str, autoreset_seconds: int, now: datetime | None = None) -> bool:
        """
        Reset manual state if it's older than autoreset_seconds.

        Returns True if state was reset.
        """
        if autoreset_seconds <= 0:
            return False
        state = self.get_state(entity_id)
        if state.last_manual_at is None:
            return False
        if now is None:
            now = datetime.now(tz=UTC)
        elapsed = (now - state.last_manual_at).total_seconds()
        if elapsed >= autoreset_seconds:
            state.reset()
            return True
        return False
