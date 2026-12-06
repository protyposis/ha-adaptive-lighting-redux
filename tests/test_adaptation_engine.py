"""Unit tests for AdaptationEngine — no HA imports."""

from __future__ import annotations

import pytest

from custom_components.adaptive_lighting_redux.adaptation_engine import (
    AdaptationDecision,
    AdaptationEngine,
    _brightness_to_pct,
    _pct_to_brightness,
    color_attrs_for_kelvin,
)
from custom_components.adaptive_lighting_redux.capability_checker import LightCapabilities
from custom_components.adaptive_lighting_redux.const import AdaptMode
from custom_components.adaptive_lighting_redux.manual_control import ManualControlTracker
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues


def _stub_kelvin_to_rgb(kelvin: int) -> tuple[int, int, int]:
    return (kelvin, 128, 0)


def make_caps(
    color_temp: bool = True,
    brightness: bool = True,
    color: bool = False,
    entity_id: str = "light.test",
) -> LightCapabilities:
    modes = set()
    if color_temp:
        modes.add("color_temp")
    elif brightness:
        modes.add("brightness")
    if color:
        modes.add("hs")
    return LightCapabilities(entity_id=entity_id, supported_color_modes=frozenset(modes))


def make_values(brightness_pct: int = 75, color_temp_kelvin: int = 4000) -> AdaptiveValues:
    return AdaptiveValues(
        brightness_pct=brightness_pct,
        color_temp_kelvin=color_temp_kelvin,
        sun_position=0.5,
    )


def fresh_tracker() -> ManualControlTracker:
    return ManualControlTracker()


ENGINE = AdaptationEngine()


def test_adapts_brightness_and_color_temp() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(brightness_pct=80, color_temp_kelvin=5000),
        capabilities=make_caps(color_temp=True, brightness=True),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert dec.has_changes
    assert "brightness" in dec.service_data
    assert "color_temp_kelvin" in dec.service_data
    assert dec.service_data["color_temp_kelvin"] == 5000


def test_no_changes_for_onoff_only_light() -> None:
    caps = LightCapabilities(entity_id="light.test", supported_color_modes=frozenset({"onoff"}))
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=caps,
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert not dec.has_changes


def test_adapt_none_produces_no_changes() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=make_caps(),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_NONE,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert not dec.has_changes


def test_adapt_partial_skips_manually_set_brightness() -> None:
    tracker = fresh_tracker()
    tracker.mark("light.test", brightness=True)
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=make_caps(),
        manual_tracker=tracker,
        adapt_mode=AdaptMode.ADAPT_PARTIAL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert "brightness" not in dec.service_data
    assert "color_temp_kelvin" in dec.service_data


def test_adapt_partial_skips_manually_set_color() -> None:
    tracker = fresh_tracker()
    tracker.mark("light.test", color=True)
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=make_caps(),
        manual_tracker=tracker,
        adapt_mode=AdaptMode.ADAPT_PARTIAL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert "color_temp_kelvin" not in dec.service_data
    assert "brightness" in dec.service_data


def test_adapt_all_ignores_manual_flags() -> None:
    tracker = fresh_tracker()
    tracker.mark("light.test", brightness=True, color=True)
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(),
        capabilities=make_caps(),
        manual_tracker=tracker,
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert "brightness" in dec.service_data
    assert "color_temp_kelvin" in dec.service_data


def test_sleep_mode_uses_sleep_values() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(brightness_pct=80, color_temp_kelvin=5000),
        capabilities=make_caps(),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        sleep_mode=True,
        sleep_brightness_pct=5,
        sleep_color_temp=1000,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert dec.service_data["color_temp_kelvin"] == 1000
    assert dec.service_data["brightness"] == _pct_to_brightness(5)


def test_sleep_toggle_always_adapts() -> None:
    tracker = fresh_tracker()
    tracker.mark("light.test", brightness=True, color=True)
    dec = ENGINE.compute_for_sleep_toggle(
        entity_id="light.test",
        sleep_mode=True,
        capabilities=make_caps(),
        adaptive_values=make_values(),
        sleep_brightness_pct=3,
        sleep_color_temp=800,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert "brightness" in dec.service_data
    assert "color_temp_kelvin" in dec.service_data
    assert dec.service_data["color_temp_kelvin"] == 800


def test_with_transition_adds_key() -> None:
    dec = AdaptationDecision(
        entity_id="light.test",
        service_data={"brightness": 200},
    ).with_transition(30)
    assert dec.service_data["transition"] == 30


def test_with_transition_zero_sets_instant() -> None:
    original = AdaptationDecision(
        entity_id="light.test",
        service_data={"brightness": 200},
    )
    result = original.with_transition(0)
    assert result.service_data["transition"] == 0


def test_pct_to_brightness_100() -> None:
    assert _pct_to_brightness(100) == 255


def test_pct_to_brightness_1() -> None:
    assert _pct_to_brightness(1) >= 1


def test_pct_to_brightness_50() -> None:
    assert _pct_to_brightness(50) == pytest.approx(128, abs=2)


def test_brightness_roundtrip() -> None:
    for pct in [1, 10, 25, 50, 75, 100]:
        b = _pct_to_brightness(pct)
        back = _brightness_to_pct(b)
        assert abs(back - pct) <= 2, f"roundtrip failed for {pct}%"


def _caps(*modes: str) -> LightCapabilities:
    return LightCapabilities(entity_id="light.x", supported_color_modes=frozenset(modes))


def test_color_attrs_native_color_temp_uses_kelvin() -> None:
    assert color_attrs_for_kelvin(_caps("color_temp"), 4500, _stub_kelvin_to_rgb) == {"color_temp_kelvin": 4500}


@pytest.mark.parametrize(
    ("requested", "expected"),
    [(1810, 2702), (2702, 2702), (6535, 6535), (7000, 6535)],
    ids=["below-min", "at-min", "at-max", "above-max"],
)
def test_native_color_temp_respects_device_range(requested: int, expected: int) -> None:
    capabilities = LightCapabilities(
        entity_id="light.test",
        supported_color_modes=frozenset({"color_temp", "hs", "xy"}),
        min_color_temp_kelvin=2702,
        max_color_temp_kelvin=6535,
    )
    assert color_attrs_for_kelvin(capabilities, requested, _stub_kelvin_to_rgb) == {"color_temp_kelvin": expected}


def test_color_attrs_color_temp_plus_rgb_still_uses_kelvin() -> None:
    assert color_attrs_for_kelvin(_caps("color_temp", "rgb"), 4500, _stub_kelvin_to_rgb) == {"color_temp_kelvin": 4500}


def test_color_attrs_rgbww_uses_kelvin() -> None:
    assert color_attrs_for_kelvin(_caps("rgbww"), 4500, _stub_kelvin_to_rgb) == {"color_temp_kelvin": 4500}


@pytest.mark.parametrize("mode", ["rgbw", "rgb", "hs", "xy"])
def test_color_attrs_color_only_calls_converter(mode) -> None:
    result = color_attrs_for_kelvin(_caps(mode), 4500, _stub_kelvin_to_rgb)
    assert result == {"rgb_color": (4500, 128, 0)}


def test_engine_emits_rgb_for_rgbw_at_daylight() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(brightness_pct=80, color_temp_kelvin=5500),
        capabilities=_caps("rgbw"),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert "color_temp_kelvin" not in dec.service_data
    assert dec.service_data["rgb_color"] == (5500, 128, 0)


def test_engine_keeps_color_temp_kelvin_for_native_ct_light() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(brightness_pct=80, color_temp_kelvin=5500),
        capabilities=_caps("color_temp"),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
    )
    assert dec.service_data["color_temp_kelvin"] == 5500
    assert "rgb_color" not in dec.service_data


def test_kelvin_clamp_caps_high_kelvin() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(color_temp_kelvin=6500),
        capabilities=make_caps(color_temp=True, brightness=True),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
        kelvin_clamp=(2700, 4000),
    )
    assert dec.service_data["color_temp_kelvin"] == 4000


def test_kelvin_clamp_raises_low_kelvin() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(color_temp_kelvin=2200),
        capabilities=make_caps(color_temp=True, brightness=True),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
        kelvin_clamp=(2700, 4000),
    )
    assert dec.service_data["color_temp_kelvin"] == 2700


def test_kelvin_clamp_within_range_unchanged() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(color_temp_kelvin=3500),
        capabilities=make_caps(color_temp=True, brightness=True),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
        kelvin_clamp=(2700, 4000),
    )
    assert dec.service_data["color_temp_kelvin"] == 3500


def test_kelvin_clamp_none_is_noop() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(color_temp_kelvin=6500),
        capabilities=make_caps(color_temp=True, brightness=True),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
        kelvin_clamp=None,
    )
    assert dec.service_data["color_temp_kelvin"] == 6500


def test_kelvin_clamp_skipped_in_sleep_mode_uses_sleep_kelvin_clamped() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(color_temp_kelvin=6500),
        capabilities=make_caps(color_temp=True, brightness=True),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
        sleep_mode=True,
        sleep_brightness_pct=1,
        sleep_color_temp=1500,
        kelvin_clamp=(2700, 4000),
    )
    assert dec.service_data["color_temp_kelvin"] == 2700


def test_sleep_toggle_applies_kelvin_clamp() -> None:
    dec = ENGINE.compute_for_sleep_toggle(
        entity_id="light.test",
        sleep_mode=False,
        capabilities=make_caps(color_temp=True, brightness=True),
        adaptive_values=make_values(color_temp_kelvin=6500),
        sleep_brightness_pct=1,
        sleep_color_temp=1500,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
        kelvin_clamp=(2700, 4000),
    )
    assert dec.service_data["color_temp_kelvin"] == 4000


def test_kelvin_clamp_swapped_bounds_normalized() -> None:
    dec = ENGINE.compute(
        entity_id="light.test",
        adaptive_values=make_values(color_temp_kelvin=6500),
        capabilities=make_caps(color_temp=True, brightness=True),
        manual_tracker=fresh_tracker(),
        adapt_mode=AdaptMode.ADAPT_ALL,
        kelvin_to_rgb=_stub_kelvin_to_rgb,
        kelvin_clamp=(4000, 2700),
    )
    assert dec.service_data["color_temp_kelvin"] == 4000
