from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from custom_components.adaptive_lighting_redux.capability_checker import (
    CM_BRIGHTNESS,
    CM_COLOR_TEMP,
    LightCapabilities,
)
from custom_components.adaptive_lighting_redux.const import (
    CONF_OVERRIDE_MAX_BRIGHTNESS,
    CONF_OVERRIDE_MAX_COLOR_TEMP,
    CONF_OVERRIDE_MIN_BRIGHTNESS,
    CONF_OVERRIDE_MIN_COLOR_TEMP,
    CONF_OVERRIDE_TURN_ON_TRANSITION,
    AdaptMode,
    WorkaroundType,
)
from custom_components.adaptive_lighting_redux.managed_light import LightOverrides, ManagedLight, from_subentry
from custom_components.adaptive_lighting_redux.manual_control import ManualState
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues


def _light(entity_id: str = "light.x") -> ManagedLight:
    return ManagedLight(entity_id=entity_id, overrides=LightOverrides(), workaround=WorkaroundType.NONE)


def _caps_both() -> LightCapabilities:
    return LightCapabilities(entity_id="light.x", supported_color_modes=frozenset({CM_BRIGHTNESS, CM_COLOR_TEMP}))


def _caps_brightness_only() -> LightCapabilities:
    return LightCapabilities(entity_id="light.x", supported_color_modes=frozenset({CM_BRIGHTNESS}))


def _values(brightness_pct: int = 70, color_temp_kelvin: int = 4000) -> AdaptiveValues:
    return AdaptiveValues(brightness_pct=brightness_pct, color_temp_kelvin=color_temp_kelvin, sun_position=0.5)


def _stub_kelvin_to_rgb(kelvin: int) -> tuple[int, int, int]:
    return (kelvin, 128, 0)


def test_stored_light_overrides_normalize_numeric_values_and_ignore_invalid_values() -> None:
    overrides = LightOverrides.from_subentry_data(
        {
            CONF_OVERRIDE_MIN_BRIGHTNESS: "20",
            CONF_OVERRIDE_MAX_BRIGHTNESS: 80.0,
            CONF_OVERRIDE_MIN_COLOR_TEMP: "invalid",
            CONF_OVERRIDE_MAX_COLOR_TEMP: [],
            CONF_OVERRIDE_TURN_ON_TRANSITION: "1.5",
        }
    )
    assert overrides.min_brightness == 20
    assert overrides.max_brightness == 80
    assert overrides.min_color_temp is None
    assert overrides.max_color_temp is None
    assert overrides.turn_on_transition == 1.5


def test_build_turn_on_patch_returns_none_when_no_capabilities() -> None:
    light = _light()
    assert light.build_turn_on_patch(AdaptMode.ADAPT_ALL, _values(), 1, 1000, _stub_kelvin_to_rgb) is None


def test_build_turn_on_patch_adapt_all_both_caps() -> None:
    light = _light()
    light._capabilities = _caps_both()
    patch = light.build_turn_on_patch(
        AdaptMode.ADAPT_ALL, _values(brightness_pct=50, color_temp_kelvin=3500), 1, 1000, _stub_kelvin_to_rgb
    )

    assert patch is not None
    assert "brightness" in patch
    assert patch["color_temp_kelvin"] == 3500


def test_build_turn_on_patch_adapt_none_returns_none() -> None:
    light = _light()
    light._capabilities = _caps_both()
    patch = light.build_turn_on_patch(AdaptMode.ADAPT_NONE, _values(), 1, 1000, _stub_kelvin_to_rgb)
    assert patch is None


def test_build_turn_on_patch_brightness_only_cap_no_color() -> None:
    light = _light()
    light._capabilities = _caps_brightness_only()
    patch = light.build_turn_on_patch(AdaptMode.ADAPT_ALL, _values(), 1, 1000, _stub_kelvin_to_rgb)

    assert patch is not None
    assert "brightness" in patch
    assert "color_temp_kelvin" not in patch


def test_build_turn_on_patch_sleep_mode_uses_sleep_values() -> None:
    light = _light()
    light._capabilities = _caps_both()
    light.sleep_mode = True
    patch = light.build_turn_on_patch(
        AdaptMode.ADAPT_ALL, _values(brightness_pct=80, color_temp_kelvin=5000), 5, 1000, _stub_kelvin_to_rgb
    )

    assert patch is not None
    assert patch["color_temp_kelvin"] == 1000
    expected_brightness = round(5 / 100 * 255)
    assert patch["brightness"] == expected_brightness


def test_build_turn_on_patch_adapt_partial_skips_manual_attrs() -> None:
    light = _light()
    light._capabilities = _caps_both()
    light._manual = ManualState(brightness_manual=True, color_manual=False)
    patch = light.build_turn_on_patch(AdaptMode.ADAPT_PARTIAL, _values(), 1, 1000, _stub_kelvin_to_rgb)

    assert patch is not None
    assert "brightness" not in patch
    assert "color_temp_kelvin" in patch


def test_mark_manual_returns_true_on_false_to_true() -> None:
    light = _light()

    assert light.mark_manual(brightness=True, color=False) is True
    assert light.mark_manual(brightness=True, color=False) is False


def test_mark_manual_returns_false_on_idempotent() -> None:
    light = _light()

    light.mark_manual(brightness=True, color=False)

    assert light.mark_manual(brightness=True, color=False) is False


def test_reset_manual_returns_true_when_was_set() -> None:
    light = _light()

    light.mark_manual(brightness=True, color=True)

    assert light.reset_manual() is True
    assert light.reset_manual() is False


def test_seed_from_ha_state_sets_is_on_and_available() -> None:
    light = _light()
    light.seed_from_ha_state("on", {})
    assert light.is_on is True
    assert light.is_available is True


def test_seed_from_ha_state_off() -> None:
    light = _light()
    light.seed_from_ha_state("off", {})
    assert light.is_on is False


def test_seed_from_ha_state_none_does_not_set_is_on() -> None:
    light = _light()
    light.is_on = True
    light.seed_from_ha_state(None, {})
    assert light.is_on is True


def test_seed_from_ha_state_none_still_updates_capabilities() -> None:
    light = _light()
    attrs: dict[str, object] = {"supported_color_modes": [CM_BRIGHTNESS]}
    light.seed_from_ha_state(None, attrs)
    assert light.capabilities is not None
    assert light.capabilities.supports_brightness is True


def test_detach_calls_unsub_and_clears() -> None:
    light = _light()
    unsub = MagicMock()
    light.state_unsub = unsub
    light.detach()

    unsub.assert_called_once()
    assert light.state_unsub is None


def test_detach_is_idempotent_when_no_unsub() -> None:
    light = _light()
    light.state_unsub = None
    light.detach()


def test_handle_state_changed_off_to_on_returns_true() -> None:
    light = _light()
    light.is_on = False
    result = light.handle_state_changed("on", None, {})
    assert result.just_turned_on is True
    assert light.is_on is True


def test_handle_state_changed_already_on_returns_false() -> None:
    light = _light()
    light.is_on = True
    result = light.handle_state_changed("on", None, {})
    assert result.just_turned_on is False


def test_handle_state_changed_turn_off_resets_manual() -> None:
    light = _light()
    light.is_on = True
    light._manual = ManualState(brightness_manual=True, color_manual=True)
    light.handle_state_changed("off", None, {})
    assert light._manual.brightness_manual is False
    assert light._manual.color_manual is False


@pytest.mark.parametrize(("offline_state", "reports_unknown"), [(None, False), ("unavailable", True)])
def test_handle_state_changed_marks_offline_light_unavailable(offline_state: str | None, reports_unknown: bool) -> None:
    light = _light()
    light.is_available = True
    light.is_on = True
    light.mark_manual(brightness=True, color=False)
    result = light.handle_state_changed(offline_state, "on", {})
    assert result.just_turned_on is False
    assert light.is_available is False
    assert light.is_on is False
    assert light.manual.brightness_manual

    if reports_unknown:
        light.handle_state_changed("unknown", offline_state, {})
        assert light.manual.brightness_manual

    light.handle_state_changed("off", "unknown" if reports_unknown else offline_state, {})
    assert not light.manual.brightness_manual


def test_handle_state_changed_reports_capability_change_first_time() -> None:
    light = _light()
    light._capabilities = None
    result = light.handle_state_changed(
        "on",
        None,
        {"supported_color_modes": ["color_temp"], "min_color_temp_kelvin": 2000, "max_color_temp_kelvin": 6500},
    )
    assert result.capabilities_changed is True


def test_handle_state_changed_no_capability_change_when_attrs_stable() -> None:
    light = _light()
    attrs: dict[str, object] = {
        "supported_color_modes": ["color_temp"],
        "min_color_temp_kelvin": 2000,
        "max_color_temp_kelvin": 6500,
    }
    light.handle_state_changed("on", None, attrs)
    result = light.handle_state_changed("on", "on", attrs)
    assert result.capabilities_changed is False


def test_handle_state_changed_ignores_non_capability_attribute_churn() -> None:
    light = _light()
    light.handle_state_changed(
        "on",
        None,
        {
            "supported_color_modes": ["color_temp"],
            "min_color_temp_kelvin": 2000,
            "max_color_temp_kelvin": 6500,
            "brightness": 100,
        },
    )

    result = light.handle_state_changed(
        "on",
        "on",
        {
            "supported_color_modes": ["color_temp"],
            "min_color_temp_kelvin": 2000,
            "max_color_temp_kelvin": 6500,
            "brightness": 200,
            "friendly_name": "Renamed light",
        },
    )

    assert result.capabilities_changed is False


def test_handle_state_changed_reports_capability_change_when_attrs_change() -> None:
    light = _light()
    light.handle_state_changed(
        "on",
        None,
        {"supported_color_modes": ["color_temp"], "min_color_temp_kelvin": 2000, "max_color_temp_kelvin": 6500},
    )
    result = light.handle_state_changed(
        "on",
        "on",
        {"supported_color_modes": ["color_temp"], "min_color_temp_kelvin": 2200, "max_color_temp_kelvin": 6500},
    )
    assert result.capabilities_changed is True


def test_from_subentry_creates_managed_light() -> None:
    data = {"light_entity_id": "light.test", "workaround": WorkaroundType.NONE.value}
    light = from_subentry(data, "light.test")
    assert light.entity_id == "light.test"
    assert light.workaround == WorkaroundType.NONE


@pytest.mark.asyncio
async def test_async_fetch_capabilities_updates_cache() -> None:
    light = _light()
    state = MagicMock()
    state.attributes = {
        "supported_color_modes": ["color_temp"],
        "min_color_temp_kelvin": 2000,
        "max_color_temp_kelvin": 6500,
    }
    hass = MagicMock()
    hass.states.get = MagicMock(return_value=state)

    result = await light.async_fetch_capabilities(hass)

    assert result is not None
    assert result is light._capabilities
    assert result.supports_brightness is True
    assert result.supports_color_temp is True
    assert result.min_color_temp_kelvin == 2000
    assert result.max_color_temp_kelvin == 6500


@pytest.mark.asyncio
async def test_async_fetch_capabilities_returns_cached_when_state_missing() -> None:
    light = _light()
    existing_caps = _caps_brightness_only()
    light._capabilities = existing_caps

    hass = MagicMock()
    hass.states.get = MagicMock(return_value=None)

    result = await light.async_fetch_capabilities(hass)

    assert result is None
    assert light._capabilities is existing_caps


@pytest.mark.asyncio
async def test_set_inflight_task_clears_on_done() -> None:
    light = _light()

    task = asyncio.create_task(asyncio.sleep(0))
    light.set_inflight_task(task)

    await task
    await asyncio.sleep(0)

    assert light._inflight_task is None


@pytest.mark.asyncio
async def test_set_inflight_task_identity_guard() -> None:
    light = _light()
    gate_a = asyncio.Event()
    gate_b = asyncio.Event()

    async def _wait(gate: asyncio.Event) -> None:
        await gate.wait()

    task_a = asyncio.create_task(_wait(gate_a))
    light.set_inflight_task(task_a)

    task_b = asyncio.create_task(_wait(gate_b))
    light.set_inflight_task(task_b)

    gate_a.set()
    await task_a
    await asyncio.sleep(0)
    assert light._inflight_task is task_b

    gate_b.set()
    await task_b
    await asyncio.sleep(0)
    assert light._inflight_task is None


@pytest.mark.asyncio
async def test_cancel_inflight_marks_task_cancelled() -> None:
    light = _light()

    task = asyncio.create_task(asyncio.sleep(3600))
    light.set_inflight_task(task)

    light.cancel_inflight()

    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0)

    assert task.cancelled() is True
    assert light._inflight_task is None


def test_cancel_inflight_noop_when_no_task() -> None:
    light = _light()

    light.cancel_inflight()

    assert light._inflight_task is None


@pytest.mark.asyncio
async def test_cancel_inflight_noop_when_already_done() -> None:
    light = _light()

    task = asyncio.create_task(asyncio.sleep(0))
    await task
    light.set_inflight_task(task)

    light.cancel_inflight()
    await asyncio.sleep(0)

    assert task.cancelled() is False
    assert light._inflight_task is None


@pytest.mark.asyncio
async def test_async_cancel_inflight_awaits_drain() -> None:
    light = _light()
    cleanup_started = asyncio.Event()
    cleanup_release = asyncio.Event()

    async def _run() -> None:
        try:
            await asyncio.sleep(3600)
        finally:
            cleanup_started.set()
            await cleanup_release.wait()

    task = asyncio.create_task(_run())
    light.set_inflight_task(task)

    drain_task = asyncio.create_task(light.async_cancel_inflight())
    await cleanup_started.wait()
    assert drain_task.done() is False

    cleanup_release.set()
    await drain_task
    assert task.done() is True
    assert light._inflight_task is None


@pytest.mark.asyncio
async def test_async_cancel_inflight_swallows_cancelled_error() -> None:
    light = _light()

    task = asyncio.create_task(asyncio.sleep(3600))
    light.set_inflight_task(task)

    await light.async_cancel_inflight()

    assert task.done() is True
    assert light._inflight_task is None


@pytest.mark.asyncio
async def test_async_cancel_inflight_noop_when_no_task() -> None:
    light = _light()

    await light.async_cancel_inflight()

    assert light._inflight_task is None


def test_record_applied_initial_call_creates_cache() -> None:
    light = _light()
    assert light.last_applied_attrs is None
    light.record_applied({"brightness": 200, "color_temp_kelvin": 4000})
    assert light.last_applied_attrs == {"brightness": 200, "color_temp_kelvin": 4000}


def test_record_applied_merges_subsequent_calls() -> None:
    light = _light()
    light.record_applied({"brightness": 200})
    light.record_applied({"color_temp_kelvin": 4000})
    assert light.last_applied_attrs == {"brightness": 200, "color_temp_kelvin": 4000}
    light.record_applied({"brightness": 150})
    assert light.last_applied_attrs == {"brightness": 150, "color_temp_kelvin": 4000}


def test_record_applied_filters_non_recordable_keys_and_none_values() -> None:
    light = _light()
    light.record_applied({"brightness": 200, "transition": 5, "entity_id": "light.foo", "color_temp_kelvin": None})
    assert light.last_applied_attrs == {"brightness": 200}
    light2 = _light()
    light2.record_applied({"transition": 5})
    assert light2.last_applied_attrs is None


def test_handle_state_changed_off_transition_clears_cache() -> None:
    light = _light()
    light.is_on = True
    light.record_applied({"brightness": 200})
    assert light.last_applied_attrs is not None
    light.handle_state_changed(new_state_str="off", old_state_str="on", attributes={})
    assert light.last_applied_attrs is None
    assert light._manual.brightness_manual is False


def test_build_turn_on_patch_kelvin_clamp_clamps_high() -> None:
    light = _light()
    light._capabilities = _caps_both()
    patch = light.build_turn_on_patch(
        AdaptMode.ADAPT_ALL,
        _values(color_temp_kelvin=6500),
        1,
        1000,
        _stub_kelvin_to_rgb,
        kelvin_clamp=(2700, 4000),
    )
    assert patch is not None
    assert patch["color_temp_kelvin"] == 4000


def test_build_turn_on_patch_kelvin_clamp_clamps_low() -> None:
    light = _light()
    light._capabilities = _caps_both()
    patch = light.build_turn_on_patch(
        AdaptMode.ADAPT_ALL,
        _values(color_temp_kelvin=2000),
        1,
        1000,
        _stub_kelvin_to_rgb,
        kelvin_clamp=(2700, 4000),
    )
    assert patch is not None
    assert patch["color_temp_kelvin"] == 2700


def test_build_turn_on_patch_kelvin_clamp_passthrough_within_bounds() -> None:
    light = _light()
    light._capabilities = _caps_both()
    patch = light.build_turn_on_patch(
        AdaptMode.ADAPT_ALL,
        _values(color_temp_kelvin=3500),
        1,
        1000,
        _stub_kelvin_to_rgb,
        kelvin_clamp=(2700, 4000),
    )
    assert patch is not None
    assert patch["color_temp_kelvin"] == 3500


def test_build_turn_on_patch_kelvin_clamp_none_means_no_clamp() -> None:
    light = _light()
    light._capabilities = _caps_both()
    patch = light.build_turn_on_patch(
        AdaptMode.ADAPT_ALL, _values(color_temp_kelvin=6500), 1, 1000, _stub_kelvin_to_rgb, kelvin_clamp=None
    )
    assert patch is not None
    assert patch["color_temp_kelvin"] == 6500


def test_build_turn_on_patch_kelvin_clamp_applied_in_sleep_mode() -> None:
    light = _light()
    light._capabilities = _caps_both()
    light.sleep_mode = True
    patch = light.build_turn_on_patch(
        AdaptMode.ADAPT_ALL,
        _values(),
        1,
        1000,
        _stub_kelvin_to_rgb,
        kelvin_clamp=(2700, 4000),
    )
    assert patch is not None
    assert patch["color_temp_kelvin"] == 2700


def test_build_turn_on_patch_kelvin_clamp_swapped_bounds_normalized() -> None:
    light = _light()
    light._capabilities = _caps_both()
    patch = light.build_turn_on_patch(
        AdaptMode.ADAPT_ALL,
        _values(color_temp_kelvin=6500),
        1,
        1000,
        _stub_kelvin_to_rgb,
        kelvin_clamp=(4000, 2700),
    )
    assert patch is not None
    assert patch["color_temp_kelvin"] == 4000


def test_mark_transition_sets_window_with_safety_margin() -> None:
    light = _light()
    now = datetime(2026, 5, 14, 12, 0, 0, tzinfo=UTC)
    light.mark_transition(now, transition_s=30, safety_margin_s=2)
    assert light.is_transitioning(now) is True
    assert light.is_transitioning(now + timedelta(seconds=31)) is True
    assert light.is_transitioning(now + timedelta(seconds=32)) is False


def test_mark_transition_zero_clears_window() -> None:
    light = _light()
    now = datetime(2026, 5, 14, 12, 0, 0, tzinfo=UTC)
    light.mark_transition(now, transition_s=10, safety_margin_s=2)
    assert light.is_transitioning(now) is True
    light.mark_transition(now, transition_s=0, safety_margin_s=2)
    assert light.is_transitioning(now) is False


def test_is_transitioning_false_before_any_mark() -> None:
    light = _light()
    assert light.is_transitioning(datetime(2026, 5, 14, 12, 0, 0, tzinfo=UTC)) is False


def test_handle_state_changed_off_clears_transition_window() -> None:
    light = _light()
    light.is_on = True
    light.mark_transition(datetime(2026, 5, 14, 12, 0, 0, tzinfo=UTC), transition_s=30, safety_margin_s=2)
    light.handle_state_changed("off", "on", {})
    assert light.is_transitioning(datetime(2026, 5, 14, 12, 0, 0, tzinfo=UTC)) is False
