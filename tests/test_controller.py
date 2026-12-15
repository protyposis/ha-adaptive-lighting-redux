"""Unit tests for Controller."""

# SimpleNamespace fakes stand in for HomeAssistant, ConfigEntry, and ConfigSubentry
# passed to Controller. spec'd MagicMocks do not help because the relevant attributes
# (entry.subentries, subentry.data, etc.) are instance attributes, not class-level.
# Migrating to the real `hass` fixture + MockConfigEntry is viable for HA-owned types
# but does not eliminate suppression: Controller itself still needs structural fakes
# (its public surface is __init__-assigned). See AGENTS.md.
from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from dataclasses import replace as dc_replace
from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch
from zoneinfo import ZoneInfo

import pytest
from astral import Observer
from homeassistant.const import STATE_ON

from custom_components.adaptive_lighting_redux.adaptation_engine import AdaptationDecision
from custom_components.adaptive_lighting_redux.capability_checker import LightCapabilities
from custom_components.adaptive_lighting_redux.const import (
    CONF_DAYLIGHT_MAX,
    CONF_DAYLIGHT_MIN,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MIN_BRIGHTNESS,
    CONF_OVERRIDE_MAX_BRIGHTNESS,
    CONF_OVERRIDE_MIN_BRIGHTNESS,
    CONF_SLEEP_TIME,
    CONF_SUNRISE_EVENT,
    CONF_TRANSITION,
    CONF_WAKE_TIME,
    CONF_WORKAROUND,
    DOMAIN,
    SUBENTRY_TYPE_LIGHT,
    WorkaroundType,
)
from custom_components.adaptive_lighting_redux.controller import (
    Controller,
    ScheduleOverride,
    SolarGeometry,
    _coerce_sun_event,
    _daylight_duration_from_options,
    _Preview,
    _PreviewFrame,
)
from custom_components.adaptive_lighting_redux.daylight_control import BrightnessRampOverrides, DaylightWindow
from custom_components.adaptive_lighting_redux.dispatcher import (
    ConfigUpdated,
    ControllerConfigUpdated,
    ControllerEnabledChanged,
    ControllerTick,
    ExternalTurnOnDetected,
    LightStateChanged,
    ManualStateChanged,
    ManualTransition,
)
from custom_components.adaptive_lighting_redux.horizon import HorizonProfile, HorizonRequestError
from custom_components.adaptive_lighting_redux.horizon_cache import HorizonCache
from custom_components.adaptive_lighting_redux.managed_light import LightOverrides, ManagedLight
from custom_components.adaptive_lighting_redux.manual_control import ManualState
from custom_components.adaptive_lighting_redux.sun_events import SunEventId
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues, SolarEvents, SunTracker
from custom_components.adaptive_lighting_redux.switch import _CONTROLLER_ENABLED_KEY


def make_hass() -> MagicMock:
    loop = asyncio.new_event_loop()

    def async_create_task(
        coro: Coroutine[object, object, object],
        **_kwargs: object,
    ) -> asyncio.Future[None]:
        fut: asyncio.Future[None] = loop.create_future()
        fut.set_result(None)
        coro.close()
        return fut

    hass = MagicMock()
    hass.states = MagicMock()
    hass.states.get = MagicMock(return_value=None)
    hass.services = MagicMock()
    hass.async_create_task = MagicMock(side_effect=async_create_task)
    hass.loop = loop
    hass.config.time_zone = "UTC"
    hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *args: fn(*args))
    hass.data = {}
    return hass


def make_entry(subentries: dict | None = None, options: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        entry_id="entry-1",
        subentries=subentries or {},
        options=options or {},
    )


def make_subentry(entity_id: str, *, subentry_type: str = SUBENTRY_TYPE_LIGHT) -> SimpleNamespace:
    return SimpleNamespace(
        subentry_id=f"subentry:{entity_id}",
        subentry_type=subentry_type,
        data={CONF_LIGHT_ENTITY_ID: entity_id},
    )


def make_state(entity_id: str, state: str, attributes: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        entity_id=entity_id,
        state=state,
        attributes=attributes or {},
        context=None,
    )


def make_solar_events() -> SolarEvents:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    return SolarEvents(
        dawn=base.replace(hour=3, minute=30),
        sunrise=base.replace(hour=4, minute=0),
        noon=base.replace(hour=12, minute=0),
        sunset=base.replace(hour=20, minute=0),
        dusk=base.replace(hour=20, minute=30),
        visible_sunrise=base.replace(hour=4, minute=0),
        visible_sunset=base.replace(hour=20, minute=0),
    )


def make_managed_light(entity_id: str, *, is_on: bool = False) -> ManagedLight:
    light = ManagedLight(
        entity_id=entity_id,
        overrides=LightOverrides(),
        workaround=WorkaroundType.NONE,
    )
    light.is_on = is_on
    return light


class _NoopAwaitable:
    def __await__(self):
        if False:
            yield None
        return None

    def close(self) -> None:
        return None


@pytest.mark.asyncio
@pytest.mark.parametrize("terrain_error", [False, True])
async def test_refresh_solar_events_preserves_unresolved_user_anchors(terrain_error: bool) -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    options = {CONF_SUNRISE_EVENT: SunEventId.VISIBLE_SUNRISE.value} if terrain_error else {}
    controller = Controller(make_hass(), make_entry(options=options))

    with (
        patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", return_value=Observer(52, 4)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_dawn", return_value=base.replace(hour=3)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunrise", return_value=base.replace(hour=4)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_noon", return_value=base.replace(hour=12)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_elevation", return_value=50.0),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunset", return_value=base.replace(hour=20)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_dusk", return_value=base.replace(hour=21)),
        patch("custom_components.adaptive_lighting_redux.controller.resolve_anchor", side_effect=[None, None]),
        patch.object(controller, "_track_horizon"),
        patch.object(HorizonCache, "get_cached_horizon", return_value=HorizonProfile((0.0, 180.0), (1.0, 2.0))),
        patch.object(controller, "_async_get_visible_sun_events", side_effect=HorizonRequestError("no crossing")),
        patch.object(controller, "_schedule_next_midnight_refresh"),
    ):
        await controller._async_refresh_solar_events()

    events = controller._solar_geometry.events
    assert events is not None
    assert events.dawn == base.replace(hour=3)
    assert events.sunrise is None
    assert events.noon == base.replace(hour=12)
    assert events.sunset is None
    assert events.dusk == base.replace(hour=21)
    assert events.raw_sunrise == base.replace(hour=4)
    assert events.raw_sunset == base.replace(hour=20)


@pytest.mark.asyncio
async def test_refresh_solar_events_populates_daylight_windows() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    controller = Controller(
        make_hass(),
        make_entry(options={CONF_DAYLIGHT_MIN: 480.0, CONF_DAYLIGHT_MAX: 960.0}),
    )

    with (
        patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer") as mock_loc,
        patch("custom_components.adaptive_lighting_redux.controller.astral_dawn", return_value=base.replace(hour=3)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunrise", return_value=base.replace(hour=4)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_noon", return_value=base.replace(hour=12)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_elevation", return_value=50.0),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunset", return_value=base.replace(hour=20)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_dusk", return_value=base.replace(hour=21)),
        patch(
            "custom_components.adaptive_lighting_redux.controller.resolve_anchor",
            side_effect=[base.replace(hour=5), base.replace(hour=19)],
        ),
        patch.object(controller, "_async_get_visible_sun_events", AsyncMock(return_value=(None, None))),
        patch.object(controller, "_schedule_next_midnight_refresh"),
    ):
        mock_loc.return_value = object()
        await controller._async_refresh_solar_events()

    solar = controller._solar_geometry
    assert solar.real_window is not None
    assert solar.user_window is not None
    assert solar.real_window.effective_sunrise == base.replace(hour=4)
    assert solar.user_window.effective_sunrise == base.replace(hour=5)


@pytest.mark.asyncio
async def test_refresh_solar_events_daylight_user_window_falls_back_to_real_on_value_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    controller = Controller(make_hass(), make_entry())
    real_window = DaylightWindow(
        effective_dawn=base.replace(hour=3),
        effective_sunrise=base.replace(hour=4),
        effective_sunset=base.replace(hour=20),
        effective_dusk=base.replace(hour=21),
    )

    with (
        patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer") as mock_loc,
        patch("custom_components.adaptive_lighting_redux.controller.astral_dawn", return_value=base.replace(hour=3)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunrise", return_value=base.replace(hour=4)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_noon", return_value=base.replace(hour=12)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_elevation", return_value=50.0),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunset", return_value=base.replace(hour=20)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_dusk", return_value=base.replace(hour=21)),
        patch(
            "custom_components.adaptive_lighting_redux.controller.resolve_anchor",
            side_effect=[base.replace(hour=5), base.replace(hour=19)],
        ),
        patch.object(controller, "_async_get_visible_sun_events", AsyncMock(return_value=(None, None))),
        patch(
            "custom_components.adaptive_lighting_redux.controller.synthesize_daylight_window",
            side_effect=[real_window, ValueError("inverted")],
        ),
        patch.object(controller, "_schedule_next_midnight_refresh"),
        caplog.at_level("WARNING"),
    ):
        mock_loc.return_value = object()
        await controller._async_refresh_solar_events()

    assert controller._solar_geometry.real_window is real_window
    assert controller._solar_geometry.user_window is real_window
    assert caplog.text.count("Failed to synthesize user daylight window") == 1


@pytest.mark.asyncio
async def test_refresh_solar_events_sets_none_when_required_raw_event_missing() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    controller = Controller(make_hass(), make_entry())

    with (
        patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer") as mock_loc,
        patch("custom_components.adaptive_lighting_redux.controller.astral_dawn", side_effect=ValueError),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunrise", return_value=base.replace(hour=4)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_noon", return_value=base.replace(hour=12)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_elevation", return_value=50.0),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunset", return_value=base.replace(hour=20)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_dusk", return_value=base.replace(hour=21)),
        patch("custom_components.adaptive_lighting_redux.controller.resolve_anchor", side_effect=[None, None]),
        patch.object(controller, "_async_get_visible_sun_events", AsyncMock(return_value=(None, None))),
        patch.object(controller, "_schedule_next_midnight_refresh"),
    ):
        mock_loc.return_value = object()
        await controller._async_refresh_solar_events()

    assert controller._solar_geometry.events is None


@pytest.mark.asyncio
async def test_async_setup_loads_subentries() -> None:
    hass = make_hass()
    entry = make_entry(
        subentries={
            "one": make_subentry("light.one"),
            "two": make_subentry("light.two"),
            "skip": make_subentry("switch.skip", subentry_type="switch"),
        }
    )
    controller = Controller(hass, entry)
    controller.async_add_light = AsyncMock()

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_track_time_interval",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_add_controller",
            new=MagicMock(),
        ),
        patch.object(controller, "_async_refresh_solar_events", AsyncMock()),
    ):
        await controller.async_setup()

    assert controller.async_add_light.await_count == 2
    controller.async_add_light.assert_any_await(entry.subentries["one"], refresh=False)
    controller.async_add_light.assert_any_await(entry.subentries["two"], refresh=False)


@pytest.mark.asyncio
async def test_async_refresh_skips_off_lights() -> None:
    hass = make_hass()
    entry = make_entry()
    controller = Controller(hass, entry)
    controller._lights["light.test"] = make_managed_light("light.test", is_on=False)
    controller._solar_geometry = SolarGeometry(events=make_solar_events())
    hass.states.get.return_value = make_state("light.test", "off")
    controller.light_controller.async_apply = AsyncMock()

    await controller.async_refresh()

    controller.light_controller.async_apply.assert_not_called()


@pytest.mark.asyncio
async def test_async_refresh_applies_to_on_lights() -> None:
    hass = make_hass()
    entry = make_entry()
    controller = Controller(hass, entry)
    light = make_managed_light("light.test", is_on=True)
    controller._lights["light.test"] = light
    controller._solar_geometry = SolarGeometry(events=make_solar_events())
    hass.states.get.return_value = make_state(
        "light.test",
        STATE_ON,
        {"supported_color_modes": ["brightness", "color_temp"]},
    )
    decision = AdaptationDecision("light.test", {"brightness": 123})
    capabilities = LightCapabilities(
        entity_id="light.test",
        supported_color_modes=frozenset({"brightness", "color_temp"}),
    )
    light._capabilities = capabilities

    async def _noop_apply() -> None:
        pass

    controller.light_controller.async_apply = MagicMock(return_value=_noop_apply())

    with patch.object(controller, "_build_decision", return_value=decision):
        await controller.async_refresh()

    controller.light_controller.async_apply.assert_called_once_with(decision)


@pytest.mark.asyncio
async def test_async_refresh_handles_none_solar_events() -> None:
    hass = make_hass()
    entry = make_entry()
    controller = Controller(hass, entry)
    light = make_managed_light("light.test", is_on=True)
    controller._lights["light.test"] = light
    hass.states.get.return_value = make_state(
        "light.test",
        STATE_ON,
        {"supported_color_modes": ["brightness"]},
    )
    light._capabilities = LightCapabilities(
        entity_id="light.test",
        supported_color_modes=frozenset({"brightness"}),
    )
    controller.light_controller.async_apply = AsyncMock()

    with (
        patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=10.0)),
        patch.object(
            controller,
            "_build_decision",
            return_value=AdaptationDecision("light.test", {"brightness": 123}),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.SunTracker.sun_position",
            return_value=None,
        ),
    ):
        await controller.async_refresh(["light.test"])

    controller.light_controller.async_apply.assert_not_awaited()


@pytest.mark.asyncio
async def test_async_refresh_skips_when_decision_matches_last_applied() -> None:
    hass = make_hass()
    entry = make_entry()
    controller = Controller(hass, entry)
    light = make_managed_light("light.test", is_on=True)
    controller._lights["light.test"] = light
    controller._solar_geometry = SolarGeometry(events=make_solar_events())
    hass.states.get.return_value = make_state(
        "light.test",
        STATE_ON,
        {"supported_color_modes": ["brightness", "color_temp"]},
    )
    decision = AdaptationDecision("light.test", {"brightness": 123, "transition": 45})
    light._capabilities = LightCapabilities(
        entity_id="light.test",
        supported_color_modes=frozenset({"brightness", "color_temp"}),
    )
    light.record_applied({"brightness": 123})
    controller.light_controller.async_apply = AsyncMock()

    with patch.object(controller, "_build_decision", return_value=decision):
        await controller.async_refresh()

    controller.light_controller.async_apply.assert_not_called()


@pytest.mark.asyncio
async def test_async_compute_adaptive_patch_handles_none_solar_events() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test", is_on=True)
    light._capabilities = LightCapabilities(
        entity_id="light.test",
        supported_color_modes=frozenset({"brightness"}),
    )
    controller._lights["light.test"] = light

    with (
        patch.object(controller, "is_enabled", return_value=True),
        patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=10.0)),
        patch(
            "custom_components.adaptive_lighting_redux.controller.SunTracker.sun_position",
            return_value=None,
        ),
    ):
        patch_data = await controller.async_compute_adaptive_patch("light.test")

    assert patch_data is None


@pytest.mark.asyncio
async def test_async_set_manual_control_marks_lights() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test")
    controller._lights["light.test"] = light

    with patch(
        "custom_components.adaptive_lighting_redux.controller.expand_light_groups",
        return_value=["light.test"],
    ):
        await controller.async_set_manual_control(["light.test"], True)
    assert light.manual.brightness_manual is True
    assert light.manual.color_manual is True

    with patch(
        "custom_components.adaptive_lighting_redux.controller.expand_light_groups",
        return_value=["light.test"],
    ):
        await controller.async_set_manual_control(["light.test"], False)
    assert light.manual == ManualState()


@pytest.mark.asyncio
async def test_async_set_manual_control_expands_light_groups_via_pure_helper() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.leaf")
    controller._lights["light.leaf"] = light

    with patch(
        "custom_components.adaptive_lighting_redux.controller.expand_light_groups",
        return_value=["light.leaf"],
    ) as expand_groups:
        await controller.async_set_manual_control(["light.group_x"], True)

    expand_groups.assert_called_once_with(controller.hass, ["light.group_x"])
    assert light.manual.brightness_manual is True
    assert light.manual.color_manual is True


@pytest.mark.asyncio
async def test_async_add_light_registers_owner_in_global_index() -> None:
    hass = make_hass()
    hass.data = {DOMAIN: {"light_owners": {}}}
    controller = Controller(hass, make_entry())

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_track_state_change_event",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.resolve_workaround_type",
            return_value=WorkaroundType.NONE,
        ),
    ):
        await controller.async_add_light(make_subentry("light.test"), refresh=False)

    assert hass.data[DOMAIN]["light_owners"] == {"light.test": "entry-1"}


@pytest.mark.asyncio
async def test_async_remove_light_cleans_up() -> None:
    hass = make_hass()
    hass.data = {DOMAIN: {"light_owners": {"light.test": "entry-1"}}}
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test")
    unsubscribe = MagicMock()
    light.state_unsub = unsubscribe
    controller._lights["light.test"] = light
    controller._active_lights.add("light.test")
    controller.light_controller.set_workaround("light.test", WorkaroundType.NONE)

    await controller.async_remove_light("light.test")

    unsubscribe.assert_called_once_with()
    assert "light.test" not in controller._lights
    assert "light.test" not in controller._active_lights
    assert hass.data[DOMAIN]["light_owners"] == {}


@pytest.mark.asyncio
async def test_async_remove_light_cancels_inflight() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test")
    light.state_unsub = MagicMock()
    inflight = asyncio.create_task(asyncio.Event().wait())
    light.set_inflight_task(inflight)
    controller._lights["light.test"] = light

    await controller.async_remove_light("light.test")

    with pytest.raises(asyncio.CancelledError):
        await inflight


@pytest.mark.asyncio
async def test_async_remove_light_clears_owner() -> None:
    hass = make_hass()
    hass.data = {DOMAIN: {"light_owners": {"light.test": "entry-1"}}}
    controller = Controller(hass, make_entry())
    controller._lights["light.test"] = make_managed_light("light.test")

    await controller.async_remove_light("light.test")

    assert hass.data[DOMAIN]["light_owners"] == {}


@pytest.mark.asyncio
async def test_async_unload_clears_all_owned_entities_from_global_index() -> None:
    hass = make_hass()
    hass.data = {
        DOMAIN: {
            "light_owners": {
                "light.a": "entry-1",
                "light.b": "entry-1",
                "light.foreign": "entry-2",
            }
        }
    }
    controller = Controller(hass, make_entry())
    controller._lights["light.a"] = make_managed_light("light.a")
    controller._lights["light.b"] = make_managed_light("light.b")

    with patch("custom_components.adaptive_lighting_redux.controller._async_remove_controller", return_value=False):
        await controller.async_unload()

    assert hass.data[DOMAIN]["light_owners"] == {"light.foreign": "entry-2"}


@pytest.mark.asyncio
async def test_async_unload_drains_inflight_tasks(caplog: pytest.LogCaptureFixture) -> None:
    hass = make_hass()
    hass.data = {DOMAIN: {"light_owners": {"light.a": "entry-1", "light.b": "entry-1"}}}
    controller = Controller(hass, make_entry())
    light_a = make_managed_light("light.a")
    light_b = make_managed_light("light.b")
    controller._lights["light.a"] = light_a
    controller._lights["light.b"] = light_b

    task_a = asyncio.create_task(asyncio.sleep(3600))
    task_b = asyncio.create_task(asyncio.sleep(3600))
    light_a.set_inflight_task(task_a)
    light_b.set_inflight_task(task_b)

    with (
        patch("custom_components.adaptive_lighting_redux.controller._async_remove_controller", return_value=False),
        caplog.at_level(logging.WARNING),
    ):
        await controller.async_unload()

    assert task_a.done() is True
    assert task_a.cancelled() is True
    assert task_b.done() is True
    assert task_b.cancelled() is True
    assert "Task was destroyed" not in caplog.text


@pytest.mark.asyncio
async def test_sleep_mode_set_and_applied() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test")
    controller._lights["light.test"] = light
    controller.async_refresh = AsyncMock()

    await controller.set_sleep_mode("light.test", True)

    assert light.sleep_mode is True
    controller.async_refresh.assert_awaited_once_with(["light.test"], transition_override=10)


@pytest.mark.asyncio
async def test_set_sleep_mode_cancels_per_light_inflight() -> None:
    controller = Controller(make_hass(), make_entry())
    light_a = make_managed_light("light.a")
    light_b = make_managed_light("light.b")
    controller._lights["light.a"] = light_a
    controller._lights["light.b"] = light_b
    controller.async_refresh = AsyncMock()

    task_a = asyncio.create_task(asyncio.sleep(3600))
    task_b = asyncio.create_task(asyncio.sleep(3600))
    light_a.set_inflight_task(task_a)
    light_b.set_inflight_task(task_b)

    await controller.set_sleep_mode("light.a", True)

    assert task_a.done() is True
    assert task_a.cancelled() is True
    assert task_b.done() is False
    assert task_b.cancelled() is False

    task_b.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task_b


@pytest.mark.asyncio
async def test_off_state_cancels_inflight() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test", is_on=True)
    controller._lights["light.test"] = light

    task = asyncio.create_task(asyncio.sleep(10))
    light.set_inflight_task(task)

    controller._async_handle_state_change(
        SimpleNamespace(
            data={
                "entity_id": "light.test",
                "old_state": make_state("light.test", "on"),
                "new_state": make_state("light.test", "off"),
            },
            context=None,
        )
    )
    await asyncio.sleep(0)

    assert task.done() is True
    assert task.cancelled() is True


def test_controller_config_updated_bounces_timer_on_interval_change() -> None:
    controller = Controller(make_hass(), make_entry(options={CONF_INTERVAL: 90}))
    first_unsub = MagicMock()
    second_unsub = MagicMock()

    with patch(
        "custom_components.adaptive_lighting_redux.controller.async_track_time_interval",
        side_effect=[first_unsub, second_unsub],
    ) as track:
        controller._start_timer()
        assert controller._current_interval_seconds == 90

        object.__setattr__(controller.entry, "options", {CONF_INTERVAL: 30})
        controller._on_controller_config_updated(ControllerConfigUpdated())

    first_unsub.assert_called_once_with()
    assert track.call_count == 2
    assert controller._current_interval_seconds == 30
    assert controller._interval_unsubscriber is second_unsub


def test_controller_config_updated_schedules_solar_refresh() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    hass = make_hass()
    controller = Controller(hass, make_entry(options={CONF_INTERVAL: 90}))
    window = DaylightWindow(
        effective_dawn=base.replace(hour=3),
        effective_sunrise=base.replace(hour=4),
        effective_sunset=base.replace(hour=20),
        effective_dusk=base.replace(hour=21),
    )
    controller._last_options_snapshot = {CONF_INTERVAL: 90}
    controller._solar_geometry = SolarGeometry(real_window=window, user_window=window)

    object.__setattr__(controller.entry, "options", {CONF_INTERVAL: 30})

    mock_refresh = AsyncMock()
    with patch.object(controller, "_async_refresh_solar_events", mock_refresh):
        controller._on_controller_config_updated(ControllerConfigUpdated())

    mock_refresh.assert_called_once()
    assert hass.async_create_task.call_count == 2


def test_controller_config_updated_noop_when_interval_unchanged() -> None:
    controller = Controller(make_hass(), make_entry(options={CONF_INTERVAL: 90}))
    unsub = MagicMock()

    with patch(
        "custom_components.adaptive_lighting_redux.controller.async_track_time_interval",
        return_value=unsub,
    ) as track:
        controller._start_timer()
        controller._on_controller_config_updated(ControllerConfigUpdated())

    unsub.assert_not_called()
    assert track.call_count == 1
    assert controller._interval_unsubscriber is unsub


def test_controller_config_updated_noop_when_timer_not_running() -> None:
    controller = Controller(make_hass(), make_entry(options={CONF_INTERVAL: 90}))

    with patch(
        "custom_components.adaptive_lighting_redux.controller.async_track_time_interval",
    ) as track:
        controller._on_controller_config_updated(ControllerConfigUpdated())

    track.assert_not_called()
    assert controller._interval_unsubscriber is None


def test_update_timer_stops_when_controller_disabled_without_adaptation_sensors() -> None:
    hass = make_hass()
    hass.data[DOMAIN] = {_CONTROLLER_ENABLED_KEY: {"entry-1": False}}
    controller = Controller(hass, make_entry(options={CONF_INTERVAL: 90}))
    controller._active_lights.add("light.test")
    unsub = MagicMock()
    controller._interval_unsubscriber = unsub
    controller._current_interval_seconds = 90

    controller._update_timer()

    unsub.assert_called_once_with()
    assert controller._interval_unsubscriber is None
    assert controller._current_interval_seconds is None


def test_update_timer_keeps_running_for_adaptation_sensors_when_controller_disabled() -> None:
    hass = make_hass()
    hass.data[DOMAIN] = {_CONTROLLER_ENABLED_KEY: {"entry-1": False}}
    controller = Controller(hass, make_entry(options={CONF_INTERVAL: 90}))
    controller._adaptation_sensors_enabled = True
    unsub = MagicMock()

    with patch(
        "custom_components.adaptive_lighting_redux.controller.async_track_time_interval",
        return_value=unsub,
    ) as track:
        controller._update_timer()

    track.assert_called_once()
    assert controller._interval_unsubscriber is unsub
    assert controller._current_interval_seconds == 90


def test_controller_enabled_changed_schedules_immediate_refresh_on_lights() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test", is_on=True)
    controller._lights["light.test"] = light
    controller.async_refresh = AsyncMock()

    controller._on_controller_enabled_changed(ControllerEnabledChanged())

    controller.async_refresh.assert_called_once_with(["light.test"], transition_override=0)


def test_controller_enabled_changed_skips_refresh_when_no_lights_on() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test", is_on=False)
    controller._lights["light.test"] = light
    controller.async_refresh = AsyncMock()

    controller._on_controller_enabled_changed(ControllerEnabledChanged())

    controller.async_refresh.assert_not_called()


def test_stop_timer_clears_current_interval() -> None:
    controller = Controller(make_hass(), make_entry(options={CONF_INTERVAL: 90}))
    unsub = MagicMock()

    with patch(
        "custom_components.adaptive_lighting_redux.controller.async_track_time_interval",
        return_value=unsub,
    ):
        controller._start_timer()
        assert controller._current_interval_seconds == 90
        controller._stop_timer()

    unsub.assert_called_once_with()
    assert controller._current_interval_seconds is None
    assert controller._interval_unsubscriber is None


@pytest.mark.asyncio
async def test_handle_interval_dispatches_tick_when_solar_events_none() -> None:
    hass = make_hass()
    tasks: list[asyncio.Task[None]] = []

    def async_create_task(coro: Coroutine[object, object, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(coro)
        tasks.append(task)
        return task

    hass.async_create_task = MagicMock(side_effect=async_create_task)
    now = datetime(2024, 6, 21, 12, tzinfo=UTC)
    controller = Controller(hass, make_entry(), adaptation_clock=lambda: now)
    window = DaylightWindow(
        effective_dawn=datetime(2024, 6, 21, 3, tzinfo=UTC),
        effective_sunrise=datetime(2024, 6, 21, 4, tzinfo=UTC),
        effective_sunset=datetime(2024, 6, 21, 20, tzinfo=UTC),
        effective_dusk=datetime(2024, 6, 21, 21, tzinfo=UTC),
    )
    controller._solar_geometry = SolarGeometry(real_window=window, user_window=window)
    ticks: list[ControllerTick] = []
    controller.dispatcher.subscribe(ControllerTick, ticks.append)

    with (
        patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=10.0)) as elevation,
        patch.object(
            SunTracker, "compute_from_position", autospec=True, side_effect=SunTracker.compute_from_position
        ) as compute,
    ):
        controller._async_handle_interval(now)
        await tasks[0]

    elevation.assert_awaited_once_with(now)
    compute.assert_called_once()
    assert compute.call_args.args[1:] == (1.0, 10.0)
    assert compute.call_args.kwargs["daylight_window"] is window
    assert len(ticks) == 1
    assert ticks[0].now == now
    assert ticks[0].adaptation_time == now
    assert ticks[0].adaptive_values.sun_position == 1.0


@pytest.mark.asyncio
async def test_handle_interval_applies_configured_sleep_time_before_natural_evening_ramp() -> None:
    hass = make_hass()
    tasks: list[asyncio.Task[None]] = []

    def async_create_task(coro: Coroutine[object, object, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(coro)
        tasks.append(task)
        return task

    hass.async_create_task = MagicMock(side_effect=async_create_task)
    now = datetime(2024, 6, 21, 20, 30, tzinfo=UTC)
    controller = Controller(
        hass,
        make_entry(
            options={
                CONF_MIN_BRIGHTNESS: 1,
                CONF_MAX_BRIGHTNESS: 100,
                CONF_SLEEP_TIME: "23:00:00",
            }
        ),
        adaptation_clock=lambda: now,
    )
    window = DaylightWindow(
        effective_dawn=datetime(2024, 6, 21, 5, tzinfo=UTC),
        effective_sunrise=datetime(2024, 6, 21, 7, tzinfo=UTC),
        effective_sunset=datetime(2024, 6, 21, 19, tzinfo=UTC),
        effective_dusk=datetime(2024, 6, 21, 21, tzinfo=UTC),
    )
    controller._solar_geometry = SolarGeometry(user_window=window)
    ticks: list[ControllerTick] = []
    controller.dispatcher.subscribe(ControllerTick, ticks.append)
    with patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=0.0)):
        controller._async_handle_interval(now)
        await tasks[0]

    assert ticks[0].adaptive_values.brightness_pct == 100


@pytest.mark.asyncio
async def test_handle_interval_does_not_compute_sun_position_without_sunrise() -> None:
    hass = make_hass()
    tasks: list[asyncio.Task[None]] = []

    def async_create_task(coro: Coroutine[object, object, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(coro)
        tasks.append(task)
        return task

    hass.async_create_task = MagicMock(side_effect=async_create_task)
    base = datetime(2024, 6, 21, tzinfo=UTC)
    controller = Controller(hass, make_entry(), adaptation_clock=lambda: base.replace(hour=12))
    solar_events = SolarEvents(
        dawn=base.replace(hour=3),
        sunrise=None,
        noon=base.replace(hour=12),
        sunset=base.replace(hour=20),
        dusk=base.replace(hour=21),
    )
    controller._solar_geometry = SolarGeometry(events=solar_events)
    ticks: list[ControllerTick] = []
    controller.dispatcher.subscribe(ControllerTick, ticks.append)

    with (
        patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=10.0)),
        patch(
            "custom_components.adaptive_lighting_redux.controller.SunTracker.sun_position",
            return_value=None,
        ),
    ):
        controller._async_handle_interval(base.replace(hour=12))
        await tasks[0]

    assert len(ticks) == 1
    assert ticks[0].adaptive_values.sun_position == 0.0


@pytest.mark.asyncio
async def test_async_update_light_rebuilds_overrides_and_dispatches() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test")
    light.overrides = LightOverrides(min_brightness=10)
    controller._lights["light.test"] = light

    received: list[ConfigUpdated] = []
    controller.dispatcher.subscribe(ConfigUpdated, received.append)
    controller.light_controller.set_workaround = MagicMock()
    controller._invalidate_room_clamp_cache = MagicMock()

    subentry = SimpleNamespace(
        subentry_id="subentry:light.test",
        subentry_type=SUBENTRY_TYPE_LIGHT,
        data={
            CONF_LIGHT_ENTITY_ID: "light.test",
            CONF_OVERRIDE_MIN_BRIGHTNESS: 25,
            CONF_OVERRIDE_MAX_BRIGHTNESS: 75,
            CONF_WORKAROUND: WorkaroundType.TRADFRI,
        },
    )

    await controller.async_update_light(subentry)

    assert light.overrides.min_brightness == 25
    assert light.overrides.max_brightness == 75
    assert light.workaround == WorkaroundType.TRADFRI
    controller.light_controller.set_workaround.assert_called_once_with("light.test", WorkaroundType.TRADFRI)
    controller._invalidate_room_clamp_cache.assert_called_once_with()
    assert received == [ConfigUpdated(entity_id="light.test")]


@pytest.mark.asyncio
async def test_async_update_light_noop_when_unchanged() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test")
    light.overrides = LightOverrides(min_brightness=25)
    light.workaround = WorkaroundType.NONE
    controller._lights["light.test"] = light

    received: list[ConfigUpdated] = []
    controller.dispatcher.subscribe(ConfigUpdated, received.append)
    controller.light_controller.set_workaround = MagicMock()
    controller._invalidate_room_clamp_cache = MagicMock()

    subentry = SimpleNamespace(
        subentry_id="subentry:light.test",
        subentry_type=SUBENTRY_TYPE_LIGHT,
        data={
            CONF_LIGHT_ENTITY_ID: "light.test",
            CONF_OVERRIDE_MIN_BRIGHTNESS: 25,
            CONF_WORKAROUND: WorkaroundType.NONE,
        },
    )

    await controller.async_update_light(subentry)

    controller.light_controller.set_workaround.assert_not_called()
    controller._invalidate_room_clamp_cache.assert_not_called()
    assert received == []


@pytest.mark.asyncio
async def test_async_update_light_skips_unknown_entity() -> None:
    controller = Controller(make_hass(), make_entry())
    received: list[ConfigUpdated] = []
    controller.dispatcher.subscribe(ConfigUpdated, received.append)

    subentry = SimpleNamespace(
        subentry_id="subentry:light.unknown",
        subentry_type=SUBENTRY_TYPE_LIGHT,
        data={CONF_LIGHT_ENTITY_ID: "light.unknown"},
    )

    await controller.async_update_light(subentry)
    assert received == []


def test_on_config_updated_refreshes_only_when_light_on() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test", is_on=False)
    controller._lights["light.test"] = light
    controller.async_refresh = AsyncMock()

    controller._on_config_updated(ConfigUpdated(entity_id="light.test"))
    controller.async_refresh.assert_not_called()

    light.is_on = True
    controller._on_config_updated(ConfigUpdated(entity_id="light.test"))

    hass.async_create_task.assert_called_once()


def _make_external_event(entity_id: str, attributes: dict) -> ExternalTurnOnDetected:
    return ExternalTurnOnDetected(
        entity_id=entity_id,
        attributes=attributes,
        context_id="external-ctx",
    )


def test_on_external_turn_on_detected_skips_unknown_entity() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    controller.async_refresh = AsyncMock()
    manual_events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)

    controller._on_external_turn_on_detected(_make_external_event("light.unknown", {"brightness": 100}))

    hass.async_create_task.assert_not_called()
    assert manual_events == []


def test_on_external_turn_on_detected_no_manual_flags_refreshes_only() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test", is_on=True)
    light.record_applied({"brightness": 200, "color_temp_kelvin": 4000})
    controller._lights["light.test"] = light
    manual_events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)
    light.mark_manual = MagicMock()

    controller._on_external_turn_on_detected(
        _make_external_event("light.test", {"brightness": 202, "color_temp_kelvin": 4010})
    )

    light.mark_manual.assert_not_called()
    assert manual_events == []
    hass.async_create_task.assert_called_once()


def test_on_external_turn_on_detected_marks_brightness_manual() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test", is_on=True)
    light.record_applied({"brightness": 200, "color_temp_kelvin": 4000})
    controller._lights["light.test"] = light
    manual_events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)
    light.mark_manual = MagicMock()

    controller._on_external_turn_on_detected(
        _make_external_event("light.test", {"brightness": 50, "color_temp_kelvin": 4010})
    )

    light.mark_manual.assert_called_once_with(brightness=True, color=False)
    assert [e.entity_id for e in manual_events] == ["light.test"]
    hass.async_create_task.assert_called_once()


def test_on_external_turn_on_detected_marks_color_manual() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test", is_on=True)
    light.record_applied({"brightness": 200, "color_temp_kelvin": 4000})
    controller._lights["light.test"] = light
    manual_events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)
    light.mark_manual = MagicMock()

    controller._on_external_turn_on_detected(
        _make_external_event("light.test", {"brightness": 202, "hs_color": (120, 80), "color_mode": "hs"})
    )

    light.mark_manual.assert_called_once_with(brightness=False, color=True)
    assert [e.entity_id for e in manual_events] == ["light.test"]
    hass.async_create_task.assert_called_once()


def test_on_external_turn_on_detected_marks_both_manual() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test", is_on=True)
    light.record_applied({"brightness": 200, "color_temp_kelvin": 4000})
    controller._lights["light.test"] = light
    manual_events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)
    light.mark_manual = MagicMock()

    controller._on_external_turn_on_detected(
        _make_external_event("light.test", {"brightness": 80, "color_temp_kelvin": 2200})
    )

    light.mark_manual.assert_called_once_with(brightness=True, color=True)
    assert [e.entity_id for e in manual_events] == ["light.test"]
    hass.async_create_task.assert_called_once()


@pytest.mark.asyncio
async def test_horizon_cache_marks_unavailable_on_request_error(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    hass.config.path = MagicMock(return_value="/tmp/al_test_cache")
    hass.data = {}
    cache = HorizonCache(hass)

    key = (48.0, 16.0)
    assert key not in cache._retry_after

    async def _raise(*_a: object, **_kw: object) -> None:
        raise HorizonRequestError("HTTP 400: BAD REQUEST")

    monkeypatch.setattr(
        "custom_components.adaptive_lighting_redux.horizon_cache.async_fetch_pvgis_horizon",
        _raise,
    )
    monkeypatch.setattr(
        "custom_components.adaptive_lighting_redux.horizon_cache.async_get_clientsession",
        lambda _hass: object(),
    )

    with pytest.raises(HorizonRequestError):
        await cache.async_get_horizon(48.0, 16.0)

    assert key in cache._retry_after


@pytest.mark.asyncio
async def test_horizon_cache_repeated_unavailable_raises_without_fetch() -> None:
    hass = make_hass()
    hass.config.path = MagicMock(return_value="/tmp/al_test_cache3")
    hass.data = {}
    cache = HorizonCache(hass)

    key = (48.0, 16.0)
    interval = timedelta(minutes=15)
    retry_at = datetime(2024, 6, 21, 12, tzinfo=UTC)
    cache._retry_after[key] = (retry_at, interval)
    hass.async_add_executor_job = AsyncMock()

    with (
        patch(
            "custom_components.adaptive_lighting_redux.horizon_cache.dt_util.utcnow",
            return_value=retry_at - timedelta(seconds=1),
        ),
        pytest.raises(HorizonRequestError, match="temporarily unavailable"),
    ):
        await cache.async_get_horizon(48.0, 16.0)

    hass.async_add_executor_job.assert_not_awaited()


def test_horizon_cache_core_config_update_clears_state() -> None:
    hass = make_hass()
    hass.data = {}
    cache = HorizonCache(hass)

    profile = MagicMock()
    cache._cache[(48.0, 16.0)] = profile
    cache._retry_after[(48.0, 16.0)] = (datetime(2024, 6, 21, 12, tzinfo=UTC), timedelta(minutes=15))

    cache._async_handle_core_config_update(MagicMock())

    assert len(cache._cache) == 0
    assert len(cache._retry_after) == 0


@pytest.mark.asyncio
async def test_async_setup_calls_refresh_solar_events() -> None:
    hass = make_hass()
    entry = make_entry()
    controller = Controller(hass, entry)

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_track_time_interval",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_add_controller",
            new=MagicMock(),
        ),
        patch.object(controller, "_async_refresh_solar_events", AsyncMock()) as mock_refresh,
    ):
        await controller.async_setup()

    mock_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_async_refresh_solar_events_updates_controller_state() -> None:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    controller = Controller(make_hass(), make_entry())

    with (
        patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer") as mock_loc,
        patch("custom_components.adaptive_lighting_redux.controller.astral_dawn", return_value=base.replace(hour=3)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunrise", return_value=base.replace(hour=4)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_noon", return_value=base.replace(hour=12)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_elevation", return_value=50.0),
        patch("custom_components.adaptive_lighting_redux.controller.astral_sunset", return_value=base.replace(hour=20)),
        patch("custom_components.adaptive_lighting_redux.controller.astral_dusk", return_value=base.replace(hour=21)),
        patch("custom_components.adaptive_lighting_redux.controller.resolve_anchor", side_effect=[None, None]),
        patch.object(controller, "_async_get_visible_sun_events", AsyncMock(return_value=(None, None))),
        patch.object(controller, "_schedule_next_midnight_refresh"),
    ):
        mock_loc.return_value = object()
        await controller._async_refresh_solar_events()

    assert controller._solar_geometry.events is not None


@pytest.mark.asyncio
async def test_calculating_solar_geometry_for_another_date_preserves_live_state() -> None:
    controller = Controller(make_hass(), make_entry())
    live_geometry = SolarGeometry(events=make_solar_events())
    controller._solar_geometry = live_geometry
    requested_day = date(2027, 6, 21)
    zone = ZoneInfo("Europe/Vienna")

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            return_value=Observer(48.2, 16.4),
        ),
        patch.object(controller, "_schedule_next_midnight_refresh") as schedule_refresh,
    ):
        geometry = await controller._async_calculate_solar_geometry(requested_day, zone)

    assert geometry.events is not None
    assert geometry.events.noon.astimezone(zone).date() == requested_day
    assert controller._solar_geometry is live_geometry
    schedule_refresh.assert_not_called()


@pytest.mark.asyncio
async def test_async_refresh_solar_events_clears_state_on_no_location() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._solar_geometry = SolarGeometry(events=make_solar_events())

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            side_effect=ValueError("no location"),
        ),
        patch.object(controller, "_schedule_next_midnight_refresh"),
    ):
        await controller._async_refresh_solar_events()

    assert controller._solar_geometry == SolarGeometry()


def test_schedule_next_midnight_refresh_registers_callback() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._solar_geometry = SolarGeometry(events=make_solar_events())
    now_utc = datetime(2024, 6, 21, 12, tzinfo=UTC)

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.dt_util.now",
            return_value=now_utc,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_track_point_in_time",
            return_value=MagicMock(),
        ) as mock_track,
    ):
        controller._schedule_next_midnight_refresh()

    mock_track.assert_called_once()
    call_args = mock_track.call_args
    assert call_args[0][1] == controller._async_midnight_refresh
    assert call_args[0][2] == datetime(2024, 6, 22, tzinfo=UTC)


def test_schedule_next_midnight_refresh_waits_for_local_date_change() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._solar_geometry = SolarGeometry(events=make_solar_events())
    timezone = ZoneInfo("America/New_York")
    now_utc = datetime(2024, 6, 21, 23, 30, tzinfo=UTC)

    with (
        patch.object(controller, "_get_tzinfo", return_value=timezone),
        patch(
            "custom_components.adaptive_lighting_redux.controller.dt_util.now",
            return_value=now_utc.astimezone(timezone),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_track_point_in_time",
            return_value=MagicMock(),
        ) as mock_track,
    ):
        controller._schedule_next_midnight_refresh()

    mock_track.assert_called_once()
    assert mock_track.call_args[0][2] == datetime(2024, 6, 22, 4, tzinfo=UTC)


def test_on_controller_tick_skips_disabled_lights_before_task_creation() -> None:
    controller = Controller(make_hass(), make_entry())
    enabled = make_managed_light("light.enabled", is_on=True)
    disabled = make_managed_light("light.disabled", is_on=True)
    controller._lights["light.enabled"] = enabled
    controller._lights["light.disabled"] = disabled
    tick = ControllerTick(
        now=datetime(2024, 6, 21, 12, tzinfo=UTC),
        adaptation_time=datetime(2024, 6, 21, 12, tzinfo=UTC),
        adaptive_values=AdaptiveValues(60, 4000, 0.5),
        transition=30,
    )

    with (
        patch.object(controller, "is_enabled", side_effect=lambda eid: eid == "light.enabled"),
        patch.object(controller, "_async_apply_tick", AsyncMock()) as apply_tick,
    ):
        controller._on_controller_tick(tick)

    apply_tick.assert_called_once()
    assert apply_tick.call_args.args[0] == "light.enabled"


def test_preview_tick_checks_only_lights_using_its_frame() -> None:
    controller = Controller(make_hass(), make_entry())
    selected = "light.selected"
    controller._lights[selected] = make_managed_light(selected, is_on=True)
    controller._lights["light.live"] = make_managed_light("light.live", is_on=True)
    now = datetime(2024, 6, 21, 12, tzinfo=UTC)
    frame = _PreviewFrame(now)
    tick = ControllerTick(
        now=now,
        preview_frame=frame,
        adaptation_time=now,
        adaptive_values=AdaptiveValues(60, 4000, 0.5),
        transition=1,
    )
    controller._preview = _Preview({selected}, frame)
    with (
        patch.object(controller, "is_enabled", return_value=True) as enabled,
        patch.object(controller, "_async_apply_tick", AsyncMock()) as apply_tick,
    ):
        controller._on_controller_tick(tick)

    enabled.assert_called_once_with(selected)
    apply_tick.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["disabled", "transitioning", "different_frame"])
async def test_tick_does_not_apply_when_light_cannot_adapt(reason: str) -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.kitchen", is_on=True)
    controller._lights[light.entity_id] = light
    light._capabilities = LightCapabilities(entity_id=light.entity_id, supported_color_modes=frozenset({"brightness"}))
    at = datetime(2024, 6, 21, 18, tzinfo=UTC)
    tick = ControllerTick(
        now=datetime(2024, 6, 21, 12, tzinfo=UTC),
        adaptation_time=at,
        adaptive_values=AdaptiveValues(60, 4000, 0.5),
        transition=30,
        preview_frame=_PreviewFrame(at) if reason == "different_frame" else None,
    )
    if reason == "transitioning":
        light.mark_transition(tick.now, transition_s=10, safety_margin_s=0)
    elif reason == "different_frame":
        controller._preview = _Preview({light.entity_id}, _PreviewFrame(tick.adaptation_time))

    with (
        patch.object(controller, "is_enabled", return_value=reason != "disabled"),
        patch.object(controller, "_build_decision") as build_decision,
    ):
        await controller._async_apply_tick(light.entity_id, light, tick, controller._snapshot_runtime_options())

    build_decision.assert_not_called()


def test_runtime_options_cache_invalidates_on_controller_config_update() -> None:
    entry = make_entry(options={CONF_TRANSITION: 10})
    controller = Controller(make_hass(), entry)

    first = controller._snapshot_runtime_options()
    assert first.transition == 10

    object.__setattr__(entry, "options", {CONF_TRANSITION: 20})
    controller._on_controller_config_updated(ControllerConfigUpdated())

    second = controller._snapshot_runtime_options()
    assert second.transition == 20
    assert second is not first


def test_configured_schedule_times_are_cached_until_config_update() -> None:
    entry = make_entry(options={CONF_WAKE_TIME: "07:00:00", CONF_SLEEP_TIME: "23:00:00"})
    controller = Controller(make_hass(), entry)

    with patch.object(controller, "_parse_config_time", wraps=controller._parse_config_time) as parse_time:
        assert controller._get_configured_schedule_times() == (time(7, 0), time(23, 0))
        assert controller._get_configured_schedule_times() == (time(7, 0), time(23, 0))
        assert parse_time.call_count == 2

        object.__setattr__(entry, "options", {CONF_WAKE_TIME: "08:00:00", CONF_SLEEP_TIME: "22:00:00"})
        controller._on_controller_config_updated(ControllerConfigUpdated())

        assert controller._get_configured_schedule_times() == (time(8, 0), time(22, 0))
        assert parse_time.call_count == 4


@pytest.mark.asyncio
async def test_async_refresh_computes_once_for_multiple_lights() -> None:
    hass = make_hass()
    entry = make_entry()
    controller = Controller(hass, entry)
    controller._solar_geometry = SolarGeometry(events=make_solar_events())

    shared = AdaptiveValues(brightness_pct=60, color_temp_kelvin=4500, sun_position=0.6)

    for i in range(3):
        eid = f"light.test{i}"
        light = make_managed_light(eid, is_on=True)
        light._capabilities = LightCapabilities(
            entity_id=eid,
            supported_color_modes=frozenset({"brightness", "color_temp"}),
        )
        controller._lights[eid] = light
        hass.states.get = MagicMock(
            return_value=make_state(eid, "on", {"supported_color_modes": ["brightness", "color_temp"]})
        )

    controller.light_controller.async_apply = AsyncMock()

    with (
        patch.object(SunTracker, "compute_from_position", return_value=shared) as mock_compute,
        patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=45.0)),
        patch.object(controller, "_build_decision", return_value=MagicMock(has_changes=False)),
    ):
        await controller.async_refresh()

    mock_compute.assert_called_once()


def test_horizon_cache_registers_with_loop_safe_async_listen() -> None:
    """Regression guard: cache must subscribe via bus.async_listen (loop-thread guaranteed).

    See docs/audits/threading-audit.md - mutating self._cache from bus.listen (sync) would
    race with async readers. async_listen guarantees callback execution on the event loop.
    """
    hass = make_hass()
    hass.data = {}
    hass.bus = SimpleNamespace(
        async_listen=MagicMock(return_value=lambda: None),
        listen=MagicMock(side_effect=AssertionError("must use async_listen, not sync listen")),
    )
    cache = HorizonCache(hass)

    cache.async_setup()

    assert hass.bus.async_listen.call_count == 1
    hass.bus.listen.assert_not_called()


def test_arm_schedule_timers_advances_past_morning_start() -> None:
    now_utc = datetime(2024, 6, 21, 7, 30, tzinfo=UTC)
    past_morning_start = datetime(2024, 6, 21, 7, 25, tzinfo=UTC)
    expected_morning_start = past_morning_start + timedelta(days=1)

    controller = Controller(make_hass(), make_entry())
    controller._schedule_override = dc_replace(
        controller._schedule_override,
        wake_time=time(8, 0),
    )

    overrides = BrightnessRampOverrides(
        morning_start=past_morning_start,
        morning_end=datetime(2024, 6, 21, 8, 0, tzinfo=UTC),
        evening_start=None,
        evening_end=None,
    )

    scheduled_at: list[datetime] = []

    def fake_track(hass: object, callback: object, at: datetime) -> MagicMock:
        scheduled_at.append(at)
        return MagicMock()

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.dt_util.utcnow",
            return_value=now_utc,
        ),
        patch.object(controller, "_current_brightness_overrides", return_value=overrides),
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_track_point_in_time",
            side_effect=fake_track,
        ),
    ):
        controller._arm_schedule_timers()

    assert len(scheduled_at) == 1
    assert scheduled_at[0] == expected_morning_start


@pytest.mark.asyncio
async def test_schedule_boundaries_clear_overrides_and_toggle_sleep() -> None:
    now = datetime(2024, 6, 21, 22, tzinfo=UTC)
    morning = now.replace(hour=6)
    evening = now.replace(hour=20)
    evening_end = now.replace(hour=21)
    day = timedelta(days=1)
    hass = make_hass()
    hass.async_create_task = asyncio.create_task
    controller = Controller(hass, make_entry())
    controller._lights["light.kitchen"] = make_managed_light("light.kitchen")
    override = ScheduleOverride(time(7), time(21), auto_sleep_mode=True)
    controller._schedule_override = override
    times = BrightnessRampOverrides(morning, morning + timedelta(hours=1), evening, evening_end)

    with (
        patch("custom_components.adaptive_lighting_redux.controller.dt_util.utcnow", return_value=now),
        patch.object(controller, "_current_brightness_overrides", return_value=times),
        patch("custom_components.adaptive_lighting_redux.controller.async_track_point_in_time") as track,
        patch.object(controller, "_async_save_schedule_override", new_callable=AsyncMock),
        patch.object(controller, "set_sleep_mode", new_callable=AsyncMock) as sleep,
    ):
        controller._arm_schedule_timers()
        scheduled = track.call_args_list
        assert {item.args[2] for item in scheduled} == {morning + day, evening + day, evening_end + day}
        for boundary in (morning + day, evening + day, evening_end + day):
            for item in scheduled:
                if item.args[2] == boundary:
                    item.args[1](boundary)
            await asyncio.sleep(0)

    assert controller._schedule_override == ScheduleOverride(None, None)
    assert sleep.await_args_list == [call("light.kitchen", False), call("light.kitchen", True)]


@pytest.mark.asyncio
async def test_invalid_stored_schedule_leaves_override_empty() -> None:
    controller = Controller(make_hass(), make_entry())

    with patch.object(controller._override_store, "async_load", return_value={"wake_time": "invalid"}):
        await controller._async_load_schedule_override()
    assert controller._schedule_override == ScheduleOverride(None, None)

    with patch.object(controller._override_store, "async_load", side_effect=OSError("cannot read schedule")):
        await controller._async_load_schedule_override()
    assert controller._schedule_override == ScheduleOverride(None, None)


@pytest.mark.asyncio
async def test_reported_adaptive_values_apply_light_overrides() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.kitchen")
    light.overrides = LightOverrides(min_brightness=5, min_color_temp=2200)
    controller._lights[light.entity_id] = light
    midnight = datetime(2024, 6, 21, tzinfo=UTC)
    events = SolarEvents(
        dawn=midnight.replace(hour=4),
        sunrise=midnight.replace(hour=5),
        noon=midnight.replace(hour=12),
        sunset=midnight.replace(hour=20),
        dusk=midnight.replace(hour=21),
    )
    shared = SunTracker(controller.get_curve_config()).compute_from_position(-1.0, 0.0, now=midnight, events=events)
    assert shared is not None

    with patch.object(controller, "_async_get_shared_adaptive_values", new_callable=AsyncMock, return_value=shared):
        assert await controller.async_get_current_adaptive_values("light.unknown") == shared
        assert await controller.async_get_current_adaptive_values(light.entity_id) == AdaptiveValues(5, 2200, -1.0)

    with patch.object(controller, "_async_get_shared_adaptive_values", new_callable=AsyncMock, return_value=None):
        assert await controller.async_get_current_adaptive_values(light.entity_id) is None


@pytest.mark.asyncio
async def test_controller_gets_visible_sun_events_for_configured_location() -> None:
    hass = make_hass()
    hass.config.latitude = 52.0
    hass.config.longitude = 4.0
    controller = Controller(hass, make_entry())
    horizon = HorizonProfile((0.0, 180.0), (1.0, 2.0))
    sunrise, sunset = await controller._async_get_visible_sun_events(date(2024, 6, 21), (52.0, 4.0), horizon)
    assert sunrise is not None
    assert sunset is not None
    assert sunrise < sunset
    controller.adaptation_clock = lambda: sunrise + (sunset - sunrise) / 2
    assert await controller.async_get_current_sun_elevation_deg() > 0


@pytest.mark.parametrize("value", [{"minutes": "bad"}, "bad", None])
def test_invalid_daylight_settings_use_safe_defaults(value: object) -> None:
    default = timedelta(hours=8)
    assert _daylight_duration_from_options({CONF_DAYLIGHT_MIN: value}, CONF_DAYLIGHT_MIN, default) == default


def test_configured_sun_event_uses_valid_value_or_fallback() -> None:
    assert _coerce_sun_event(SunEventId.CIVIL_DAWN, SunEventId.SUNRISE) is SunEventId.CIVIL_DAWN
    assert _coerce_sun_event("bad", SunEventId.SUNRISE) is SunEventId.SUNRISE


@pytest.mark.asyncio
async def test_helper_returns_none_when_no_geometry() -> None:
    controller = Controller(make_hass(), make_entry())
    now = datetime(2024, 6, 21, 12, tzinfo=UTC)

    result = await controller._async_compute_shared_adaptive_values(now, controller._snapshot_runtime_options())

    assert result is None
    assert controller._suspended is True
    assert controller._interval_unsubscriber is None


@pytest.mark.asyncio
async def test_helper_returns_none_when_elevation_raises() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._solar_geometry = SolarGeometry(events=make_solar_events())
    now = datetime(2024, 6, 21, 12, tzinfo=UTC)

    with patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(side_effect=ValueError("no elevation"))):
        result = await controller._async_compute_shared_adaptive_values(now, controller._snapshot_runtime_options())

    assert result is None
    assert controller._suspended is True


@pytest.mark.asyncio
async def test_helper_returns_values_when_geometry_present() -> None:
    controller = Controller(make_hass(), make_entry())
    base = datetime(2024, 6, 21, tzinfo=UTC)
    controller._solar_geometry = SolarGeometry(
        events=make_solar_events(),
        user_window=DaylightWindow(
            effective_dawn=base.replace(hour=3),
            effective_sunrise=base.replace(hour=4),
            effective_sunset=base.replace(hour=20),
            effective_dusk=base.replace(hour=21),
        ),
    )
    now = datetime(2024, 6, 21, 12, tzinfo=UTC)

    with patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=45.0)):
        result = await controller._async_compute_shared_adaptive_values(now, controller._snapshot_runtime_options())

    assert isinstance(result, AdaptiveValues)
    assert controller._suspended is False


@pytest.mark.asyncio
async def test_shared_adaptive_values_cache_reuses_value_within_bucket() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._solar_geometry = SolarGeometry(events=make_solar_events())
    now = datetime(2024, 6, 21, 12, 0, 0, tzinfo=UTC)

    with patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=45.0)) as mock_elevation:
        first = await controller._async_get_shared_adaptive_values(now, controller._snapshot_runtime_options())
        second = await controller._async_get_shared_adaptive_values(now, controller._snapshot_runtime_options())

    assert first is not None
    assert first is second
    assert mock_elevation.await_count == 1


@pytest.mark.asyncio
async def test_concurrent_live_cache_misses_share_values() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._solar_geometry = SolarGeometry(events=make_solar_events())
    now = datetime(2024, 6, 21, 12, tzinfo=UTC)
    calculating = asyncio.Event()
    waiting = asyncio.Event()
    release = asyncio.Event()

    async def elevation(_now: datetime) -> float:
        calculating.set()
        await release.wait()
        return 45

    async def second_lookup() -> AdaptiveValues | None:
        waiting.set()
        return await controller._async_get_shared_adaptive_values(now, controller._snapshot_runtime_options())

    with patch.object(controller, "_async_get_sun_elevation_deg", side_effect=elevation) as lookup:
        first = asyncio.create_task(
            controller._async_get_shared_adaptive_values(now, controller._snapshot_runtime_options())
        )
        await calculating.wait()
        second = asyncio.create_task(second_lookup())
        await waiting.wait()
        release.set()
        first_values, second_values = await asyncio.gather(first, second)

    assert first_values is not None
    assert first_values is second_values
    lookup.assert_awaited_once()


@pytest.mark.asyncio
async def test_shared_adaptive_values_cache_recomputes_after_invalidation() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._solar_geometry = SolarGeometry(events=make_solar_events())
    now = datetime(2024, 6, 21, 12, 0, 0, tzinfo=UTC)

    with patch.object(controller, "_async_get_sun_elevation_deg", AsyncMock(return_value=45.0)) as mock_elevation:
        first = await controller._async_get_shared_adaptive_values(now, controller._snapshot_runtime_options())
        controller._invalidate_shared_adaptive_values_cache()
        second = await controller._async_get_shared_adaptive_values(now, controller._snapshot_runtime_options())

    assert first is not None
    assert second is not None
    assert first is not second
    assert mock_elevation.await_count == 2


@pytest.mark.asyncio
async def test_enter_suspension_is_idempotent(caplog: pytest.LogCaptureFixture) -> None:
    controller = Controller(make_hass(), make_entry())
    assert controller._suspended is False

    with caplog.at_level("INFO"):
        await controller._enter_suspension()
        await controller._enter_suspension()

    assert controller._suspended is True
    assert caplog.text.count("Adaptive lighting suspended") == 1


@pytest.mark.asyncio
async def test_exit_suspension_restarts_timer_and_refreshes() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._suspended = True
    controller._interval_unsubscriber = None
    fake_unsub = MagicMock()

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_track_time_interval",
            return_value=fake_unsub,
        ),
        patch.object(controller, "async_refresh", AsyncMock()),
    ):
        await controller._exit_suspension()

    assert controller._suspended is False
    assert controller._interval_unsubscriber is fake_unsub


@pytest.mark.asyncio
async def test_try_resume_no_op_when_not_suspended() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._suspended = False

    with patch.object(controller, "_async_refresh_solar_events", AsyncMock()) as mock_refresh:
        await controller._async_try_resume()

    mock_refresh.assert_not_called()


@pytest.mark.asyncio
async def test_try_resume_exits_when_geometry_recovered() -> None:
    controller = Controller(make_hass(), make_entry())
    controller._suspended = True
    fake_unsub = MagicMock()

    def _set_events() -> None:
        controller._solar_geometry = SolarGeometry(events=make_solar_events())

    with (
        patch.object(
            controller,
            "_async_refresh_solar_events",
            AsyncMock(side_effect=lambda: _set_events()),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.async_track_time_interval",
            return_value=fake_unsub,
        ),
        patch.object(controller, "async_refresh", AsyncMock()),
    ):
        await controller._async_try_resume()

    assert controller._suspended is False


def test_manual_activated_event_cancels_inflight() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test", is_on=True)
    controller._lights["light.test"] = light
    task = MagicMock(spec=asyncio.Task)
    task.done.return_value = False
    light.set_inflight_task(task)

    controller._on_manual_state_changed_for_cancel(
        ManualStateChanged(entity_id="light.test", transition=ManualTransition.ACTIVATED)
    )

    task.cancel.assert_called_once()


def test_manual_refresh_event_does_not_cancel() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test", is_on=True)
    controller._lights["light.test"] = light
    task = MagicMock(spec=asyncio.Task)
    task.done.return_value = False
    light.set_inflight_task(task)

    controller._on_manual_state_changed_for_cancel(
        ManualStateChanged(entity_id="light.test", transition=ManualTransition.REFRESH)
    )

    task.cancel.assert_not_called()


def test_manual_reset_event_does_not_cancel() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test", is_on=True)
    controller._lights["light.test"] = light
    task = MagicMock(spec=asyncio.Task)
    task.done.return_value = False
    light.set_inflight_task(task)

    controller._on_manual_state_changed_for_cancel(
        ManualStateChanged(entity_id="light.test", transition=ManualTransition.RESET)
    )

    task.cancel.assert_not_called()


@pytest.mark.asyncio
async def test_async_apply_light_supersede_cancels_old_task() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test", is_on=True)
    light._capabilities = LightCapabilities(
        entity_id="light.test",
        supported_color_modes=frozenset({"brightness"}),
    )
    controller._lights["light.test"] = light

    old_task: MagicMock = MagicMock(spec=asyncio.Task)
    old_task.done.return_value = False
    light.set_inflight_task(old_task)

    decision = AdaptationDecision("light.test", {"brightness": 100})

    loop = asyncio.get_event_loop()
    new_task: asyncio.Future[None] = loop.create_future()
    new_task.set_result(None)
    hass.async_create_task = MagicMock(return_value=new_task)
    controller.light_controller.async_apply = MagicMock(return_value=_NoopAwaitable())

    shared = AdaptiveValues(brightness_pct=60, color_temp_kelvin=4500, sun_position=0.6)
    with patch.object(controller, "_build_decision", return_value=decision):
        await controller._async_apply_light(
            "light.test",
            light,
            shared=shared,
            runtime=controller._snapshot_runtime_options(),
            transition=0,
            now=datetime(2024, 6, 21, 12, tzinfo=UTC),
        )

    old_task.cancel.assert_called_once()


@pytest.mark.asyncio
async def test_async_apply_light_cancelled_error_skips_record_applied() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test", is_on=True)
    light._capabilities = LightCapabilities(
        entity_id="light.test",
        supported_color_modes=frozenset({"brightness"}),
    )
    controller._lights["light.test"] = light

    decision = AdaptationDecision("light.test", {"brightness": 100})

    loop = asyncio.get_event_loop()
    cancelled_fut: asyncio.Future[None] = loop.create_future()
    cancelled_fut.cancel()

    hass.async_create_task = MagicMock(return_value=cancelled_fut)
    controller.light_controller.async_apply = MagicMock(return_value=_NoopAwaitable())

    shared = AdaptiveValues(brightness_pct=60, color_temp_kelvin=4500, sun_position=0.6)
    with patch.object(controller, "_build_decision", return_value=decision):
        await controller._async_apply_light(
            "light.test",
            light,
            shared=shared,
            runtime=controller._snapshot_runtime_options(),
            transition=0,
            now=datetime(2024, 6, 21, 12, tzinfo=UTC),
        )

    assert light._last_applied_attrs is None


@pytest.mark.asyncio
async def test_set_manual_control_publishes_activated_on_actual_change() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test")
    controller._lights["light.test"] = light
    manual_events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)

    with patch(
        "custom_components.adaptive_lighting_redux.controller.expand_light_groups",
        return_value=["light.test"],
    ):
        await controller.async_set_manual_control(["light.test"], True)

    assert len(manual_events) == 1
    assert manual_events[0].transition == ManualTransition.ACTIVATED


@pytest.mark.asyncio
async def test_set_manual_control_publishes_refresh_when_idempotent() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test")
    light.mark_manual(brightness=True, color=True)
    controller._lights["light.test"] = light
    manual_events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)

    with patch(
        "custom_components.adaptive_lighting_redux.controller.expand_light_groups",
        return_value=["light.test"],
    ):
        await controller.async_set_manual_control(["light.test"], True)

    assert len(manual_events) == 1
    assert manual_events[0].transition == ManualTransition.REFRESH


def test_state_change_publishes_light_state_changed() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test", is_on=False)
    controller._lights["light.test"] = light
    manual_events: list[ManualStateChanged] = []
    light_events: list[LightStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)
    controller.dispatcher.subscribe(LightStateChanged, light_events.append)

    event = SimpleNamespace(
        data={
            "entity_id": "light.test",
            "old_state": make_state("light.test", "off"),
            "new_state": make_state("light.test", "on"),
        },
        context=None,
    )
    controller._async_handle_state_change(event)

    assert light_events == [LightStateChanged(entity_id="light.test")]
    assert manual_events == []


def test_external_turn_on_classified_manual_publishes_activated() -> None:
    hass = make_hass()
    controller = Controller(hass, make_entry())
    light = make_managed_light("light.test", is_on=True)
    light.record_applied({"brightness": 200, "color_temp_kelvin": 4000})
    controller._lights["light.test"] = light
    manual_events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)

    controller._on_external_turn_on_detected(
        _make_external_event("light.test", {"brightness": 50, "color_temp_kelvin": 4010})
    )

    assert len(manual_events) == 1
    assert manual_events[0].transition == ManualTransition.ACTIVATED


def test_handle_manual_service_call_returns_activated_on_first_call() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test", is_on=True)
    controller._lights["light.test"] = light

    result = controller.handle_manual_service_call_for_entity(
        "light.test",
        context_id="ctx1",
        has_brightness=True,
        has_color=False,
    )

    assert result == ManualTransition.ACTIVATED


def test_handle_manual_service_call_returns_refresh_on_idempotent_call() -> None:
    controller = Controller(make_hass(), make_entry())
    light = make_managed_light("light.test", is_on=True)
    light.mark_manual(brightness=True, color=False)
    controller._lights["light.test"] = light

    result = controller.handle_manual_service_call_for_entity(
        "light.test",
        context_id="ctx1",
        has_brightness=True,
        has_color=False,
    )

    assert result == ManualTransition.REFRESH


def test_handle_manual_service_call_returns_none_for_unknown_entity() -> None:
    controller = Controller(make_hass(), make_entry())

    result = controller.handle_manual_service_call_for_entity(
        "light.unknown",
        context_id="ctx1",
        has_brightness=True,
        has_color=False,
    )

    assert result is None


def test_get_turn_on_transition_returns_none_when_not_configured() -> None:
    controller = Controller(make_hass(), make_entry())
    assert controller.get_turn_on_transition("light.test") is None


def test_get_turn_on_transition_returns_controller_value() -> None:
    controller = Controller(make_hass(), make_entry(options={"turn_on_transition": 5}))
    assert controller.get_turn_on_transition("light.test") == 5


def test_get_turn_on_transition_light_override_wins() -> None:
    controller = Controller(make_hass(), make_entry(options={"turn_on_transition": 5}))
    light = make_managed_light("light.test")
    light.overrides = LightOverrides(turn_on_transition=10, turn_on_transition_override=True)
    controller._lights["light.test"] = light
    assert controller.get_turn_on_transition("light.test") == 10


def test_get_turn_on_transition_preserves_zero() -> None:
    controller = Controller(make_hass(), make_entry(options={"turn_on_transition": 0}))
    assert controller.get_turn_on_transition("light.test") == 0


def test_get_turn_on_transition_falls_back_for_unknown_light() -> None:
    controller = Controller(make_hass(), make_entry(options={"turn_on_transition": 7}))
    assert controller.get_turn_on_transition("light.unknown") == 7


def test_get_turn_on_transition_disable_ignores_controller() -> None:
    controller = Controller(make_hass(), make_entry(options={"turn_on_transition": 5}))
    light = make_managed_light("light.test")
    light.overrides = LightOverrides(turn_on_transition_override=True)
    controller._lights["light.test"] = light
    assert controller.get_turn_on_transition("light.test") is None


def test_get_turn_on_transition_override_uses_custom_value() -> None:
    controller = Controller(make_hass(), make_entry(options={"turn_on_transition": 5}))
    light = make_managed_light("light.test")
    light.overrides = LightOverrides(turn_on_transition=10, turn_on_transition_override=True)
    controller._lights["light.test"] = light
    assert controller.get_turn_on_transition("light.test") == 10


def test_get_turn_on_transition_no_override_uses_controller() -> None:
    controller = Controller(make_hass(), make_entry(options={"turn_on_transition": 5}))
    light = make_managed_light("light.test")
    light.overrides = LightOverrides(turn_on_transition=10, turn_on_transition_override=False)
    controller._lights["light.test"] = light
    assert controller.get_turn_on_transition("light.test") == 5
