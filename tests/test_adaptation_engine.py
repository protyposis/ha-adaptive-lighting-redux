"""Unit tests for AdaptationEngine — no HA imports."""

from __future__ import annotations

import pytest
from adaptive_lighting_redux.adaptation_engine import (
    AdaptationDecision,
    AdaptationEngine,
    _brightness_to_pct,
    _pct_to_brightness,
)
from adaptive_lighting_redux.capability_checker import LightCapabilities
from adaptive_lighting_redux.const import AdaptMode
from adaptive_lighting_redux.manual_control import ManualControlTracker
from adaptive_lighting_redux.sun_tracker import AdaptiveValues

# ── Helpers ───────────────────────────────────────────────────────────────────


def make_caps(color_temp=True, brightness=True, color=False, entity_id="light.test"):
    modes = set()
    if color_temp:
        modes.add("color_temp")
    elif brightness:
        modes.add("brightness")
    if color:
        modes.add("hs")
    return LightCapabilities(entity_id=entity_id, supported_color_modes=frozenset(modes))


def make_values(brightness_pct=75, color_temp_kelvin=4000):
    return AdaptiveValues(
        brightness_pct=brightness_pct,
        color_temp_kelvin=color_temp_kelvin,
        sun_position=0.5,
    )


def fresh_tracker():
    return ManualControlTracker()


ENGINE = AdaptationEngine()


# ── Basic adaptation ──────────────────────────────────────────────────────────


def test_adapts_brightness_and_color_temp():
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(brightness_pct=80, color_temp_kelvin=5000),
        capabilities=make_caps(color_temp=True, brightness=True),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
    )
    assert dec.has_changes
    assert "brightness" in dec.service_data
    assert "color_temp_kelvin" in dec.service_data
    assert dec.service_data["color_temp_kelvin"] == 5000


def test_no_changes_for_onoff_only_light():
    caps = LightCapabilities(entity_id="light.test", supported_color_modes=frozenset({"onoff"}))
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=caps,
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
    )
    assert not dec.has_changes


def test_adapt_none_produces_no_changes():
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=make_caps(),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_NONE,
    )
    assert not dec.has_changes


# ── Manual state interaction ──────────────────────────────────────────────────


def test_adapt_unspecified_skips_manually_set_brightness():
    tracker = fresh_tracker()
    tracker.mark("light.test", brightness=True)
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=make_caps(),
        manual_tracker=tracker,
        adapt_mode=AdaptMode.ADAPT_UNSPECIFIED,
    )
    assert "brightness" not in dec.service_data
    assert "color_temp_kelvin" in dec.service_data  # color not marked manual


def test_adapt_unspecified_skips_manually_set_color():
    tracker = fresh_tracker()
    tracker.mark("light.test", color=True)
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=make_caps(),
        manual_tracker=tracker,
        adapt_mode=AdaptMode.ADAPT_UNSPECIFIED,
    )
    assert "color_temp_kelvin" not in dec.service_data
    assert "brightness" in dec.service_data  # brightness not marked manual


def test_adapt_all_ignores_manual_flags():
    tracker = fresh_tracker()
    tracker.mark("light.test", brightness=True, color=True)
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=make_caps(),
        manual_tracker=tracker,
        adapt_mode=AdaptMode.ADAPT_ALL,
    )
    assert "brightness" in dec.service_data
    assert "color_temp_kelvin" in dec.service_data


# ── Sleep mode ────────────────────────────────────────────────────────────────


def test_sleep_mode_uses_sleep_values():
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(brightness_pct=80, color_temp_kelvin=5000),
        capabilities=make_caps(),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        sleep_mode=True,
        sleep_brightness_pct=5,
        sleep_color_temp=1000,
    )
    assert dec.service_data["color_temp_kelvin"] == 1000
    assert dec.service_data["brightness"] == _pct_to_brightness(5)


def test_sleep_toggle_always_adapts():
    tracker = fresh_tracker()
    tracker.mark("light.test", brightness=True, color=True)
    dec = ENGINE.compute_for_sleep_toggle(
        entity_id="light.test",
        sleep_mode=True,
        capabilities=make_caps(),
        adaptive_values=make_values(),
        sleep_brightness_pct=3,
        sleep_color_temp=800,
    )
    assert "brightness" in dec.service_data
    assert "color_temp_kelvin" in dec.service_data
    assert dec.service_data["color_temp_kelvin"] == 800


# ── Transition ────────────────────────────────────────────────────────────────


def test_with_transition_adds_key():
    dec = AdaptationDecision(
        entity_id="light.test",
        service_data={"brightness": 200},
    ).with_transition(30)
    assert dec.service_data["transition"] == 30


def test_with_transition_zero_sets_instant():
    original = AdaptationDecision(
        entity_id="light.test",
        service_data={"brightness": 200},
    )
    result = original.with_transition(0)
    assert result.service_data["transition"] == 0


# ── Brightness conversion ─────────────────────────────────────────────────────


def test_pct_to_brightness_100():
    assert _pct_to_brightness(100) == 255


def test_pct_to_brightness_1():
    assert _pct_to_brightness(1) >= 1


def test_pct_to_brightness_50():
    assert _pct_to_brightness(50) == pytest.approx(128, abs=2)


def test_brightness_roundtrip():
    for pct in [1, 10, 25, 50, 75, 100]:
        b = _pct_to_brightness(pct)
        back = _brightness_to_pct(b)
        assert abs(back - pct) <= 2, f"roundtrip failed for {pct}%"
