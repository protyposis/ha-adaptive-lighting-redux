"""Unit tests for ManualControlTracker — no HA imports."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from freezegun import freeze_time

from custom_components.adaptive_lighting_redux.const import AdaptMode
from custom_components.adaptive_lighting_redux.manual_control import (
    ManualControlTracker,
    ManualState,
    ServiceCallInfo,
)

_AL_CTX = "01ARZ3NDEKTSV4RRFFQ69G5FAV"


def _is_al(context_id: str) -> bool:
    return context_id == _AL_CTX


def al_ctx() -> str:
    return _AL_CTX


def user_ctx() -> str:
    return "user_context_99"


def make_call(
    entity_id="light.test",
    context_id=None,
    has_brightness=False,
    has_color=False,
    light_was_on=True,
) -> ServiceCallInfo:
    return ServiceCallInfo(
        context_id=context_id or user_ctx(),
        entity_id=entity_id,
        has_brightness=has_brightness,
        has_color=has_color,
        light_was_on=light_was_on,
    )


# ── ManualState ───────────────────────────────────────────────────────────────


def test_manual_state_initial() -> None:
    s = ManualState()
    assert not s.brightness_manual
    assert not s.color_manual
    assert not s.any_manual
    assert not s.all_manual


def test_manual_state_mark_brightness() -> None:
    s = ManualState()
    s.mark(brightness=True)
    assert s.brightness_manual
    assert not s.color_manual
    assert s.any_manual
    assert not s.all_manual


def test_manual_state_mark_both() -> None:
    s = ManualState()
    s.mark(brightness=True, color=True)
    assert s.all_manual


def test_manual_state_reset() -> None:
    s = ManualState()
    s.mark(brightness=True, color=True)
    s.reset()
    assert not s.any_manual
    assert s.last_manual_at is None


# ── ManualControlTracker: context detection ───────────────────────────────────


def test_alx_context_recognized() -> None:
    tracker = ManualControlTracker(_is_al)
    assert tracker.is_alx_context(al_ctx())
    assert not tracker.is_alx_context(user_ctx())


# ── ManualControlTracker: service call processing ─────────────────────────────


def test_al_call_resets_manual_state() -> None:
    tracker = ManualControlTracker(_is_al)
    tracker.mark("light.test", brightness=True, color=True)
    call = make_call(context_id=al_ctx(), has_brightness=True, has_color=True)
    tracker.process_service_call(call, AdaptMode.ADAPT_PARTIAL)
    state = tracker.get_state("light.test")
    assert not state.any_manual


def test_user_call_on_on_light_marks_brightness() -> None:
    tracker = ManualControlTracker(_is_al)
    call = make_call(has_brightness=True, has_color=False, light_was_on=True)
    tracker.process_service_call(call, AdaptMode.ADAPT_PARTIAL)
    state = tracker.get_state("light.test")
    assert state.brightness_manual
    assert not state.color_manual


def test_user_call_on_on_light_marks_color() -> None:
    tracker = ManualControlTracker(_is_al)
    call = make_call(has_brightness=False, has_color=True, light_was_on=True)
    tracker.process_service_call(call, AdaptMode.ADAPT_PARTIAL)
    state = tracker.get_state("light.test")
    assert not state.brightness_manual
    assert state.color_manual


def test_adapt_all_never_marks_manual_on_turn_on() -> None:
    tracker = ManualControlTracker(_is_al)
    call = make_call(has_brightness=True, has_color=True, light_was_on=False)
    tracker.process_service_call(call, AdaptMode.ADAPT_ALL)
    state = tracker.get_state("light.test")
    assert not state.any_manual  # ADAPT_ALL: AL will override anyway


def test_adapt_none_marks_all_on_bare_turn_on() -> None:
    tracker = ManualControlTracker(_is_al)
    call = make_call(has_brightness=False, has_color=False, light_was_on=False)
    tracker.process_service_call(call, AdaptMode.ADAPT_NONE)
    state = tracker.get_state("light.test")
    assert state.brightness_manual
    assert state.color_manual


# ── Adaptation decisions ──────────────────────────────────────────────────────


def test_adapt_all_always_adapts() -> None:
    tracker = ManualControlTracker(_is_al)
    tracker.mark("light.test", brightness=True, color=True)
    assert tracker.should_adapt_brightness("light.test", AdaptMode.ADAPT_ALL)
    assert tracker.should_adapt_color("light.test", AdaptMode.ADAPT_ALL)


def test_adapt_none_never_adapts() -> None:
    tracker = ManualControlTracker(_is_al)
    assert not tracker.should_adapt_brightness("light.test", AdaptMode.ADAPT_NONE)
    assert not tracker.should_adapt_color("light.test", AdaptMode.ADAPT_NONE)


def test_adapt_partial_respects_manual_flags() -> None:
    tracker = ManualControlTracker(_is_al)
    tracker.mark("light.test", brightness=True)
    assert not tracker.should_adapt_brightness("light.test", AdaptMode.ADAPT_PARTIAL)
    assert tracker.should_adapt_color("light.test", AdaptMode.ADAPT_PARTIAL)


# ── Auto-reset ────────────────────────────────────────────────────────────────

_MANUAL_CHANGE_AT = datetime(2024, 6, 21, 12, tzinfo=UTC)


def test_auto_reset_expired() -> None:
    tracker = ManualControlTracker(_is_al)
    tracker.mark("light.test", brightness=True)
    state = tracker.get_state("light.test")
    state.last_manual_at = _MANUAL_CHANGE_AT
    with freeze_time(_MANUAL_CHANGE_AT + timedelta(minutes=1)):
        reset = tracker.auto_reset_if_expired("light.test", autoreset_seconds=60)
    assert reset
    assert not state.any_manual


def test_auto_reset_not_expired() -> None:
    tracker = ManualControlTracker(_is_al)
    tracker.mark("light.test", color=True)
    tracker.get_state("light.test").last_manual_at = _MANUAL_CHANGE_AT
    reset = tracker.auto_reset_if_expired(
        "light.test", autoreset_seconds=60, now=_MANUAL_CHANGE_AT + timedelta(seconds=59)
    )
    assert not reset
    assert tracker.get_state("light.test").color_manual


def test_auto_reset_zero_disabled() -> None:
    tracker = ManualControlTracker(_is_al)
    tracker.mark("light.test", brightness=True)
    state = tracker.get_state("light.test")
    state.last_manual_at = _MANUAL_CHANGE_AT
    reset = tracker.auto_reset_if_expired("light.test", autoreset_seconds=0, now=_MANUAL_CHANGE_AT + timedelta(days=1))
    assert not reset  # autoreset disabled
