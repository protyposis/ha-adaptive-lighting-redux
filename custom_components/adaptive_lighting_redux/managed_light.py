"""
ManagedLight: per-light runtime object.

Owns all state for a single light entity managed by one AL controller:
  - config overrides (from subentry)
  - sleep mode flag
  - is_on / is_available
  - capability cache
  - manual control state
  - workaround type
  - its own HA state-listener unsubscribe handle

The controller creates one ManagedLight per subentry and delegates all
per-light logic here. Pure-Python helpers (AdaptationEngine, SunTracker,
ManualControlTracker) are called from here, keeping the controller as a
thin orchestrator.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, cast

from .adaptation_engine import KelvinToRgb, color_attrs_for_kelvin
from .capability_checker import LightCapabilities
from .const import (
    COLOR_ATTRS,
    CONF_OVERRIDE_ADAPT_MODE,
    CONF_OVERRIDE_MAX_BRIGHTNESS,
    CONF_OVERRIDE_MAX_COLOR_TEMP,
    CONF_OVERRIDE_MIN_BRIGHTNESS,
    CONF_OVERRIDE_MIN_COLOR_TEMP,
    CONF_OVERRIDE_TURN_ON_TRANSITION,
    CONF_OVERRIDE_TURN_ON_TRANSITION_OVERRIDE,
    CONF_WORKAROUND,
    AdaptMode,
    WorkaroundType,
    coerce_override_adapt_mode,
)
from .manual_control import ManualControlTracker, ManualState, ServiceCallInfo
from .sun_tracker import AdaptiveValues

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

_RECORDABLE_ATTRS = frozenset(
    {
        "brightness",
        "color_temp_kelvin",
        "hs_color",
        "rgb_color",
        "rgbw_color",
        "rgbww_color",
        "xy_color",
    }
)


@dataclass
class LightOverrides:
    """Per-light config overrides from the subentry."""

    min_color_temp: int | None = None
    max_color_temp: int | None = None
    min_brightness: int | None = None
    max_brightness: int | None = None
    adapt_mode: AdaptMode | None = None
    turn_on_transition: float | None = None
    turn_on_transition_override: bool = False

    @classmethod
    def from_subentry_data(cls, data: Mapping[str, object]) -> LightOverrides:
        return cls(
            min_color_temp=_optional_int(data.get(CONF_OVERRIDE_MIN_COLOR_TEMP)),
            max_color_temp=_optional_int(data.get(CONF_OVERRIDE_MAX_COLOR_TEMP)),
            min_brightness=_optional_int(data.get(CONF_OVERRIDE_MIN_BRIGHTNESS)),
            max_brightness=_optional_int(data.get(CONF_OVERRIDE_MAX_BRIGHTNESS)),
            adapt_mode=coerce_override_adapt_mode(data.get(CONF_OVERRIDE_ADAPT_MODE)),
            turn_on_transition=_optional_float(data.get(CONF_OVERRIDE_TURN_ON_TRANSITION)),
            turn_on_transition_override=bool(data.get(CONF_OVERRIDE_TURN_ON_TRANSITION_OVERRIDE, False)),
        )


@dataclass(frozen=True)
class StateChangeResult:
    """Outcome of a state-change event for one managed light."""

    just_turned_on: bool
    capabilities_changed: bool


class ManagedLight:
    """
    Runtime state for a single managed light entity.

    Lifecycle:
      1. Created by controller when a subentry is registered.
      2. attach(hass) — seeds capabilities from current HA state.
      3. handle_state_changed(...) — called on every HA state-change event.
      4. handle_manual_service_call(...) — called when a non-AL turn_on arrives.
      5. handle_sleep_mode_changed(enabled) — called by the sleep-mode service.
      6. build_turn_on_patch(capabilities) — called synchronously by interceptor.
      7. Removed by controller when subentry is deleted.
    """

    def __init__(
        self,
        entity_id: str,
        overrides: LightOverrides,
        workaround: WorkaroundType,
    ) -> None:
        self.entity_id = entity_id
        self.overrides = overrides
        self.workaround = workaround

        self.is_on: bool = False
        self.is_available: bool = False
        self.sleep_mode: bool = False
        self.intensity = 100

        self._capabilities: LightCapabilities | None = None
        self._manual: ManualState = ManualState()
        self._last_applied_attrs: dict[str, object] | None = None
        self._last_adaptive_values: AdaptiveValues | None = None
        self._last_room_clamp: tuple[int, int] | None = None
        self._transition_until: datetime | None = None
        self._inflight_task: asyncio.Task[None] | None = None

        # Unsubscribe handle for the HA state-change listener (set by controller)
        self.state_unsub: Callable[[], None] | None = None

    def adaptive_values(self, shared: AdaptiveValues) -> AdaptiveValues:
        return shared.with_overrides(
            min_brightness=self.overrides.min_brightness,
            max_brightness=self.overrides.max_brightness,
            min_color_temp=self.overrides.min_color_temp,
            max_color_temp=self.overrides.max_color_temp,
            intensity=self.intensity,
        )

    # ── Capability access ──────────────────────────────────────────────────────

    @property
    def capabilities(self) -> LightCapabilities | None:
        return self._capabilities

    def update_capabilities_from_attributes(self, attributes: dict[str, object]) -> bool:
        """
        Refresh capabilities from a state attributes dict.

        Returns True if the new capabilities differ from the previous ones
        (or none were cached yet). Callers use this to decide whether room-
        scoped caches need to be invalidated.
        """
        new_caps = LightCapabilities.from_state_attributes(self.entity_id, attributes)
        changed = self._capabilities != new_caps
        self._capabilities = new_caps
        return changed

    async def async_fetch_capabilities(self, hass: HomeAssistant) -> LightCapabilities | None:
        state = hass.states.get(self.entity_id)
        if state is None:
            return None
        self.update_capabilities_from_attributes(dict(state.attributes))
        return self._capabilities

    # ── Manual state access ────────────────────────────────────────────────────

    @property
    def manual(self) -> ManualState:
        return self._manual

    def reset_manual(self) -> bool:
        before_b = self._manual.brightness_manual
        before_c = self._manual.color_manual
        self._manual.reset()
        return before_b or before_c

    def mark_manual(self, *, brightness: bool, color: bool) -> bool:
        caps = self._capabilities
        effective_brightness = brightness and (caps is None or caps.supports_brightness)
        effective_color = color and (caps is None or caps.supports_color or caps.supports_color_temp)
        before_b = self._manual.brightness_manual
        before_c = self._manual.color_manual
        self._manual.mark(brightness=effective_brightness, color=effective_color)
        return (effective_brightness and not before_b) or (effective_color and not before_c)

    def record_applied(self, patch: Mapping[str, object]) -> None:
        recordable = {k: v for k, v in patch.items() if k in _RECORDABLE_ATTRS and v is not None}
        if not recordable:
            return
        if self._last_applied_attrs is None:
            self._last_applied_attrs = {}
        self._last_applied_attrs.update(recordable)

    @property
    def last_applied_attrs(self) -> Mapping[str, object] | None:
        return self._last_applied_attrs

    def invalidate_applied(self, *, brightness: bool, color: bool) -> None:
        """Forget values that may no longer match the light."""
        last = self._last_applied_attrs
        if last is None:
            return
        if brightness:
            last.pop("brightness", None)
        if color:
            for attr in last.keys() & COLOR_ATTRS:
                last.pop(attr, None)

    def record_compute_inputs(
        self,
        adaptive_values: AdaptiveValues,
        room_clamp: tuple[int, int] | None,
    ) -> None:
        """Cache the most recent adaptive curve output and room clamp used for this light."""
        self._last_adaptive_values = adaptive_values
        self._last_room_clamp = room_clamp

    @property
    def last_adaptive_values(self) -> AdaptiveValues | None:
        return self._last_adaptive_values

    @property
    def last_room_clamp(self) -> tuple[int, int] | None:
        return self._last_room_clamp

    def matches_last_applied(self, patch: Mapping[str, object]) -> bool:
        """True if every recordable attr in `patch` equals what was last applied."""
        last = self._last_applied_attrs
        if last is None:
            return False
        for key, value in patch.items():
            if key not in _RECORDABLE_ATTRS or value is None:
                continue
            if last.get(key) != value:
                return False
        return True

    def mark_transition(self, now: datetime, transition_s: float, safety_margin_s: int) -> None:
        if transition_s <= 0:
            self._transition_until = None
            return
        self._transition_until = now + timedelta(seconds=transition_s + safety_margin_s)

    def is_transitioning(self, now: datetime) -> bool:
        return self._transition_until is not None and now < self._transition_until

    # ── Event handlers ─────────────────────────────────────────────────────────

    def handle_state_changed(
        self,
        new_state_str: str | None,
        old_state_str: str | None,
        attributes: dict[str, object],
    ) -> StateChangeResult:
        """
        Process a HA state-change event.

        The returned ``capabilities_changed`` flag must drive room-scoped
        cache invalidation in the controller; it is only true when the new
        attributes produce a different ``LightCapabilities`` than before.
        """
        self.is_available = new_state_str not in (None, "unavailable")
        if not self.is_available:
            self.is_on = False
            return StateChangeResult(just_turned_on=False, capabilities_changed=False)

        was_on = self.is_on
        self.is_on = new_state_str == "on"

        capabilities_changed = self.update_capabilities_from_attributes(attributes)

        just_turned_on = self.is_on and not was_on

        if new_state_str == "off" and old_state_str != "off":
            _LOGGER.debug("state: %s turned off — clearing manual state and last-applied attrs", self.entity_id)
            self._manual.reset()
            self._last_applied_attrs = None
            self._transition_until = None

        return StateChangeResult(just_turned_on=just_turned_on, capabilities_changed=capabilities_changed)

    def handle_manual_service_call(
        self,
        info: ServiceCallInfo,
        adapt_mode: AdaptMode,
    ) -> bool:
        """Process a non-AL light.turn_on detected as a manual change.

        Returns True iff the call caused an actual ACTIVATED transition
        (i.e. at least one flag went from False → True).
        """
        before_b = self._manual.brightness_manual
        before_c = self._manual.color_manual
        tracker = ManualControlTracker()
        tracker._states[self.entity_id] = self._manual
        tracker.process_service_call(info, adapt_mode)
        after_b = self._manual.brightness_manual
        after_c = self._manual.color_manual
        return (after_b and not before_b) or (after_c and not before_c)

    def handle_sleep_mode_changed(self, enabled: bool) -> None:
        """Update sleep mode flag."""
        self.sleep_mode = enabled

    def build_turn_on_patch(
        self,
        adapt_mode: AdaptMode,
        adaptive_values: AdaptiveValues,
        sleep_brightness_pct: int,
        sleep_color_temp: int,
        kelvin_to_rgb: KelvinToRgb,
        kelvin_clamp: tuple[int, int] | None = None,
        *,
        sleep_mode: bool | None = None,
    ) -> dict[str, object] | None:
        """
        Return the service_data to inject into an intercepted turn_on call.

        Called synchronously by the interceptor before HA executes the service.
        Returns None when there is nothing to inject (no capabilities yet, or
        nothing permitted by adapt_mode + manual state).

        ``kelvin_clamp`` is an optional ``(min_k, max_k)`` applied AFTER the
        ideal/sleep kelvin has been selected, so the ideal target is preserved
        but each light is held within the room intersection.
        """
        caps = self._capabilities
        if caps is None:
            return None

        tracker = ManualControlTracker()
        tracker._states[self.entity_id] = self._manual

        effective_sleep_mode = self.sleep_mode if sleep_mode is None else sleep_mode
        if effective_sleep_mode:
            brightness_pct = sleep_brightness_pct
            color_temp_k = sleep_color_temp
        else:
            brightness_pct = adaptive_values.brightness_pct
            color_temp_k = adaptive_values.color_temp_kelvin

        if kelvin_clamp is not None:
            color_temp_k = _clamp_kelvin(color_temp_k, kelvin_clamp)

        patch: dict[str, object] = {}
        if caps.supports_brightness and tracker.should_adapt_brightness(self.entity_id, adapt_mode):
            patch["brightness"] = _pct_to_brightness(brightness_pct)
        if caps.supports_color_temp and tracker.should_adapt_color(self.entity_id, adapt_mode):
            patch.update(color_attrs_for_kelvin(caps, color_temp_k, kelvin_to_rgb))

        return patch if patch else None

    # ── Seed from current HA state ─────────────────────────────────────────────

    def seed_from_ha_state(self, state_str: str | None, attributes: dict[str, object]) -> None:
        """Seed is_on and capabilities from the current HA state at attach time."""
        if state_str is not None:
            self.is_available = state_str != "unavailable"
            self.is_on = state_str == "on"
        self.update_capabilities_from_attributes(attributes)

    # ── Cleanup ────────────────────────────────────────────────────────────────

    def detach(self) -> None:
        """Unsubscribe the HA state listener and clear state."""
        if self.state_unsub is not None:
            self.state_unsub()
            self.state_unsub = None

    def set_inflight_task(self, task: asyncio.Task[None]) -> None:
        self._inflight_task = task
        task.add_done_callback(self._on_inflight_done)

    def cancel_inflight(self) -> None:
        task = self._inflight_task
        if task is not None and not task.done():
            task.cancel()

    async def async_cancel_inflight(self) -> None:
        task = self._inflight_task
        if task is None or task.done():
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    def _on_inflight_done(self, task: asyncio.Task[None]) -> None:
        if self._inflight_task is task:
            self._inflight_task = None


# ── Helpers ────────────────────────────────────────────────────────────────────


def from_subentry(subentry_data: Mapping[str, object], entity_id: str) -> ManagedLight:
    """Construct a ManagedLight from a subentry data dict."""
    overrides = LightOverrides.from_subentry_data(subentry_data)
    workaround = WorkaroundType(cast(str, subentry_data.get(CONF_WORKAROUND, WorkaroundType.AUTO)))
    return ManagedLight(entity_id=entity_id, overrides=overrides, workaround=workaround)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, (str, float)):
        try:
            return int(value)
        except TypeError, ValueError:
            return None
    return None


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, float):
        return value
    if isinstance(value, (str, int)):
        try:
            return float(value)
        except TypeError, ValueError:
            return None
    return None


def _pct_to_brightness(pct: int) -> int:
    return max(1, min(255, round(pct * 255 / 100)))


def _clamp_kelvin(kelvin: int, bounds: tuple[int, int]) -> int:
    lo, hi = bounds
    if lo > hi:
        lo, hi = hi, lo
    return max(lo, min(hi, kelvin))
