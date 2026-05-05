"""Unit tests for AdaptiveLightingCoordinator."""

# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingTypeArgument=false, reportPrivateUsage=false, reportUntypedFunctionDecorator=false, reportUnusedCallResult=false, reportArgumentType=false
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import STATE_ON

from custom_components.adaptive_lighting_redux.adaptation_engine import AdaptationDecision
from custom_components.adaptive_lighting_redux.capability_checker import LightCapabilities
from custom_components.adaptive_lighting_redux.const import (
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_OVERRIDE_MAX_BRIGHTNESS,
    CONF_OVERRIDE_MIN_BRIGHTNESS,
    CONF_WORKAROUND,
    DOMAIN,
    SUBENTRY_TYPE_LIGHT,
    WorkaroundType,
)
from custom_components.adaptive_lighting_redux.coordinator import AdaptiveLightingCoordinator
from custom_components.adaptive_lighting_redux.dispatcher import ConfigUpdated, ControllerConfigUpdated
from custom_components.adaptive_lighting_redux.horizon import HorizonRequestError
from custom_components.adaptive_lighting_redux.managed_light import LightOverrides, ManagedLight
from custom_components.adaptive_lighting_redux.manual_control import ManualState
from custom_components.adaptive_lighting_redux.sun_tracker import SolarEvents


def make_hass() -> MagicMock:
    def async_create_task(coro):
        coro.close()
        return MagicMock()

    hass = MagicMock()
    hass.states = MagicMock()
    hass.states.get = MagicMock(return_value=None)
    hass.services = MagicMock()
    hass.async_create_task = MagicMock(side_effect=async_create_task)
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
    )


def make_managed_light(entity_id: str, *, is_on: bool = False) -> ManagedLight:
    light = ManagedLight(
        entity_id=entity_id,
        overrides=LightOverrides(),
        workaround=WorkaroundType.NONE,
    )
    light.is_on = is_on
    return light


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
    coordinator = AdaptiveLightingCoordinator(hass, entry)
    coordinator.async_add_light = AsyncMock()

    with (
        patch(
            "custom_components.adaptive_lighting_redux.coordinator.async_track_time_interval",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.coordinator.async_add_coordinator",
            new=MagicMock(),
        ),
    ):
        await coordinator.async_setup()

    assert coordinator.async_add_light.await_count == 2
    coordinator.async_add_light.assert_any_await(entry.subentries["one"], refresh=False)
    coordinator.async_add_light.assert_any_await(entry.subentries["two"], refresh=False)


@pytest.mark.asyncio
async def test_async_refresh_skips_off_lights() -> None:
    hass = make_hass()
    entry = make_entry()
    coordinator = AdaptiveLightingCoordinator(hass, entry)
    coordinator._lights["light.test"] = make_managed_light("light.test", is_on=False)
    hass.states.get.return_value = make_state("light.test", "off")
    coordinator.light_controller.async_apply = AsyncMock()

    with patch.object(coordinator, "_get_solar_events", return_value=make_solar_events()):
        await coordinator.async_refresh()

    coordinator.light_controller.async_apply.assert_not_called()


@pytest.mark.asyncio
async def test_async_refresh_applies_to_on_lights() -> None:
    hass = make_hass()
    entry = make_entry()
    coordinator = AdaptiveLightingCoordinator(hass, entry)
    light = make_managed_light("light.test", is_on=True)
    coordinator._lights["light.test"] = light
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
    coordinator.light_controller.async_apply = AsyncMock()

    with (
        patch.object(coordinator, "_get_solar_events", return_value=make_solar_events()),
        patch.object(coordinator, "_build_decision", return_value=decision),
    ):
        await coordinator.async_refresh()

    coordinator.light_controller.async_apply.assert_awaited_once_with(decision)


@pytest.mark.asyncio
async def test_async_set_manual_control_marks_lights() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry())
    light = make_managed_light("light.test")
    coordinator._lights["light.test"] = light

    with patch(
        "custom_components.adaptive_lighting_redux.coordinator.expand_light_groups",
        return_value=["light.test"],
    ):
        await coordinator.async_set_manual_control(["light.test"], True)
    assert light.manual.brightness_manual is True
    assert light.manual.color_manual is True

    with patch(
        "custom_components.adaptive_lighting_redux.coordinator.expand_light_groups",
        return_value=["light.test"],
    ):
        await coordinator.async_set_manual_control(["light.test"], False)
    assert light.manual == ManualState()


@pytest.mark.asyncio
async def test_async_set_manual_control_expands_light_groups_via_pure_helper() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry())
    light = make_managed_light("light.leaf")
    coordinator._lights["light.leaf"] = light

    with patch(
        "custom_components.adaptive_lighting_redux.coordinator.expand_light_groups",
        return_value=["light.leaf"],
    ) as expand_groups:
        await coordinator.async_set_manual_control(["light.group_x"], True)

    expand_groups.assert_called_once_with(coordinator.hass, ["light.group_x"])
    assert light.manual.brightness_manual is True
    assert light.manual.color_manual is True


@pytest.mark.asyncio
async def test_async_add_light_registers_owner_in_global_index() -> None:
    hass = make_hass()
    hass.data = {DOMAIN: {"light_owners": {}}}
    coordinator = AdaptiveLightingCoordinator(hass, make_entry())

    with patch(
        "custom_components.adaptive_lighting_redux.coordinator.async_track_state_change_event",
        return_value=MagicMock(),
    ):
        await coordinator.async_add_light(make_subentry("light.test"), refresh=False)

    assert hass.data[DOMAIN]["light_owners"] == {"light.test": "entry-1"}


@pytest.mark.asyncio
async def test_async_remove_light_cleans_up() -> None:
    hass = make_hass()
    hass.data = {DOMAIN: {"light_owners": {"light.test": "entry-1"}}}
    coordinator = AdaptiveLightingCoordinator(hass, make_entry())
    light = make_managed_light("light.test")
    unsubscribe = MagicMock()
    light.state_unsub = unsubscribe
    coordinator._lights["light.test"] = light
    coordinator._active_lights.add("light.test")
    coordinator.light_controller.set_workaround("light.test", WorkaroundType.NONE)

    await coordinator.async_remove_light("light.test")

    unsubscribe.assert_called_once_with()
    assert "light.test" not in coordinator._lights
    assert "light.test" not in coordinator._active_lights
    assert hass.data[DOMAIN]["light_owners"] == {}


@pytest.mark.asyncio
async def test_async_remove_light_clears_owner() -> None:
    hass = make_hass()
    hass.data = {DOMAIN: {"light_owners": {"light.test": "entry-1"}}}
    coordinator = AdaptiveLightingCoordinator(hass, make_entry())
    coordinator._lights["light.test"] = make_managed_light("light.test")

    await coordinator.async_remove_light("light.test")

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
    coordinator = AdaptiveLightingCoordinator(hass, make_entry())
    coordinator._lights["light.a"] = make_managed_light("light.a")
    coordinator._lights["light.b"] = make_managed_light("light.b")

    with patch("custom_components.adaptive_lighting_redux.coordinator._async_remove_coordinator", return_value=False):
        await coordinator.async_unload()

    assert hass.data[DOMAIN]["light_owners"] == {"light.foreign": "entry-2"}


@pytest.mark.asyncio
async def test_sleep_mode_set_and_applied() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry())
    light = make_managed_light("light.test")
    coordinator._lights["light.test"] = light
    coordinator.async_refresh = AsyncMock()

    await coordinator.set_sleep_mode("light.test", True)

    assert light.sleep_mode is True
    coordinator.async_refresh.assert_awaited_once_with(["light.test"])


def test_controller_config_updated_bounces_timer_on_interval_change() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry(options={CONF_INTERVAL: 90}))
    first_unsub = MagicMock()
    second_unsub = MagicMock()

    with patch(
        "custom_components.adaptive_lighting_redux.coordinator.async_track_time_interval",
        side_effect=[first_unsub, second_unsub],
    ) as track:
        coordinator._start_timer()
        assert coordinator._current_interval_seconds == 90

        object.__setattr__(coordinator.entry, "options", {CONF_INTERVAL: 30})
        coordinator._on_controller_config_updated(ControllerConfigUpdated())

    first_unsub.assert_called_once_with()
    assert track.call_count == 2
    assert coordinator._current_interval_seconds == 30
    assert coordinator._interval_unsubscriber is second_unsub


def test_controller_config_updated_noop_when_interval_unchanged() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry(options={CONF_INTERVAL: 90}))
    unsub = MagicMock()

    with patch(
        "custom_components.adaptive_lighting_redux.coordinator.async_track_time_interval",
        return_value=unsub,
    ) as track:
        coordinator._start_timer()
        coordinator._on_controller_config_updated(ControllerConfigUpdated())

    unsub.assert_not_called()
    assert track.call_count == 1
    assert coordinator._interval_unsubscriber is unsub


def test_controller_config_updated_noop_when_timer_not_running() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry(options={CONF_INTERVAL: 90}))

    with patch(
        "custom_components.adaptive_lighting_redux.coordinator.async_track_time_interval",
    ) as track:
        coordinator._on_controller_config_updated(ControllerConfigUpdated())

    track.assert_not_called()
    assert coordinator._interval_unsubscriber is None


def test_stop_timer_clears_current_interval() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry(options={CONF_INTERVAL: 90}))
    unsub = MagicMock()

    with patch(
        "custom_components.adaptive_lighting_redux.coordinator.async_track_time_interval",
        return_value=unsub,
    ):
        coordinator._start_timer()
        assert coordinator._current_interval_seconds == 90
        coordinator._stop_timer()

    unsub.assert_called_once_with()
    assert coordinator._current_interval_seconds is None
    assert coordinator._interval_unsubscriber is None


@pytest.mark.asyncio
async def test_async_update_light_rebuilds_overrides_and_dispatches() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry())
    light = make_managed_light("light.test")
    light.overrides = LightOverrides(min_brightness=10)
    coordinator._lights["light.test"] = light

    received: list[ConfigUpdated] = []
    coordinator.dispatcher.subscribe(ConfigUpdated, received.append)
    coordinator.light_controller.set_workaround = MagicMock()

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

    await coordinator.async_update_light(subentry)

    assert light.overrides.min_brightness == 25
    assert light.overrides.max_brightness == 75
    assert light.workaround == WorkaroundType.TRADFRI
    coordinator.light_controller.set_workaround.assert_called_once_with("light.test", WorkaroundType.TRADFRI)
    assert received == [ConfigUpdated(entity_id="light.test")]


@pytest.mark.asyncio
async def test_async_update_light_noop_when_unchanged() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry())
    light = make_managed_light("light.test")
    light.overrides = LightOverrides(min_brightness=25)
    light.workaround = WorkaroundType.NONE
    coordinator._lights["light.test"] = light

    received: list[ConfigUpdated] = []
    coordinator.dispatcher.subscribe(ConfigUpdated, received.append)
    coordinator.light_controller.set_workaround = MagicMock()

    subentry = SimpleNamespace(
        subentry_id="subentry:light.test",
        subentry_type=SUBENTRY_TYPE_LIGHT,
        data={CONF_LIGHT_ENTITY_ID: "light.test", CONF_OVERRIDE_MIN_BRIGHTNESS: 25},
    )

    await coordinator.async_update_light(subentry)

    coordinator.light_controller.set_workaround.assert_not_called()
    assert received == []


@pytest.mark.asyncio
async def test_async_update_light_skips_unknown_entity() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry())
    received: list[ConfigUpdated] = []
    coordinator.dispatcher.subscribe(ConfigUpdated, received.append)

    subentry = SimpleNamespace(
        subentry_id="subentry:light.unknown",
        subentry_type=SUBENTRY_TYPE_LIGHT,
        data={CONF_LIGHT_ENTITY_ID: "light.unknown"},
    )

    await coordinator.async_update_light(subentry)
    assert received == []


def test_on_config_updated_refreshes_only_when_light_on() -> None:
    hass = make_hass()
    coordinator = AdaptiveLightingCoordinator(hass, make_entry())
    light = make_managed_light("light.test", is_on=False)
    coordinator._lights["light.test"] = light
    coordinator.async_refresh = AsyncMock()

    coordinator._on_config_updated(ConfigUpdated(entity_id="light.test"))
    coordinator.async_refresh.assert_not_called()

    light.is_on = True
    coordinator._on_config_updated(ConfigUpdated(entity_id="light.test"))

    hass.async_create_task.assert_called_once()


def test_get_horizon_sets_unavailable_flag_on_request_error() -> None:
    hass = make_hass()
    hass.config.path = MagicMock(return_value="/tmp/al_test_cache")
    entry = make_entry()
    coordinator = AdaptiveLightingCoordinator(hass, entry)

    def _raise_http400(*_a: object, **_kw: object) -> None:
        raise HorizonRequestError("PVGIS horizon request failed with HTTP 400: BAD REQUEST")

    assert not coordinator._horizon_unavailable

    with (
        patch(
            "custom_components.adaptive_lighting_redux.coordinator.fetch_pvgis_horizon",
            side_effect=_raise_http400,
        ),
        pytest.raises(HorizonRequestError),
    ):
        coordinator._get_horizon(48.0, 16.0)

    assert coordinator._horizon_unavailable


def test_get_visible_sun_events_logs_once_on_repeated_http400(caplog: pytest.LogCaptureFixture) -> None:
    hass = make_hass()
    hass.config.path = MagicMock(return_value="/tmp/al_test_cache2")
    entry = make_entry()
    coordinator = AdaptiveLightingCoordinator(hass, entry)

    location = MagicMock()
    location.observer.latitude = 48.0
    location.observer.longitude = 16.0
    location.timezone = "Europe/Vienna"

    def _raise(*_a: object, **_kw: object) -> None:
        raise HorizonRequestError("PVGIS horizon request failed with HTTP 400: BAD REQUEST")

    today = date(2024, 6, 21)

    with (
        patch(
            "custom_components.adaptive_lighting_redux.coordinator.sun_helper.get_astral_location",
            return_value=(location, 200.0),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.coordinator.fetch_pvgis_horizon",
            side_effect=_raise,
        ),
        caplog.at_level(logging.DEBUG, logger="custom_components.adaptive_lighting_redux.coordinator"),
    ):
        coordinator._get_visible_sun_events(today)
        coordinator._get_visible_sun_events(today)
        coordinator._get_visible_sun_events(today)

    matching = [r for r in caplog.records if "Visible sunrise/sunset unavailable" in r.message]
    assert len(matching) == 1


def test_core_config_update_resets_horizon_state() -> None:
    hass = make_hass()
    entry = make_entry()
    coordinator = AdaptiveLightingCoordinator(hass, entry)

    coordinator._horizon_cache_key = (48.0, 16.0)
    coordinator._horizon_cache = MagicMock()
    coordinator._horizon_unavailable = True

    coordinator._async_handle_core_config_update(MagicMock())

    assert coordinator._horizon_unavailable is False
    assert coordinator._horizon_cache_key is None
    assert coordinator._horizon_cache is None
