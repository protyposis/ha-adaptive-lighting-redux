"""Unit tests for AdaptiveLightingCoordinator."""

# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingTypeArgument=false, reportPrivateUsage=false, reportUntypedFunctionDecorator=false, reportUnusedCallResult=false, reportArgumentType=false
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import STATE_ON

from custom_components.adaptive_lighting_redux.adaptation_engine import AdaptationDecision
from custom_components.adaptive_lighting_redux.capability_checker import LightCapabilities
from custom_components.adaptive_lighting_redux.const import (
    CONF_LIGHT_ENTITY_ID,
    SUBENTRY_TYPE_LIGHT,
    WorkaroundType,
)
from custom_components.adaptive_lighting_redux.coordinator import AdaptiveLightingCoordinator
from custom_components.adaptive_lighting_redux.manual_control import ManualState
from custom_components.adaptive_lighting_redux.sun_tracker import SolarEvents


def make_hass() -> MagicMock:
    """Create a minimal hass mock."""
    hass = MagicMock()
    hass.states = MagicMock()
    hass.states.get = MagicMock(return_value=None)
    hass.services = MagicMock()
    hass.async_create_task = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *args: fn(*args))
    hass.data = {}
    return hass


def make_entry(subentries: dict | None = None, options: dict | None = None) -> SimpleNamespace:
    """Create a minimal config entry stub."""
    return SimpleNamespace(
        entry_id="entry-1",
        subentries=subentries or {},
        options=options or {},
    )


def make_subentry(entity_id: str, *, subentry_type: str = SUBENTRY_TYPE_LIGHT) -> SimpleNamespace:
    """Create a minimal light subentry stub."""
    return SimpleNamespace(
        subentry_type=subentry_type,
        data={CONF_LIGHT_ENTITY_ID: entity_id},
    )


def make_state(entity_id: str, state: str, attributes: dict | None = None) -> SimpleNamespace:
    """Create a minimal state stub."""
    return SimpleNamespace(
        entity_id=entity_id,
        state=state,
        attributes=attributes or {},
        context=None,
    )


def make_solar_events() -> SolarEvents:
    """Create deterministic solar events."""
    base = datetime(2024, 6, 21, tzinfo=UTC)
    return SolarEvents(
        dawn=base.replace(hour=3, minute=30),
        sunrise=base.replace(hour=4, minute=0),
        noon=base.replace(hour=12, minute=0),
        sunset=base.replace(hour=20, minute=0),
        dusk=base.replace(hour=20, minute=30),
    )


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
            "custom_components.adaptive_lighting_redux.services.async_setup_services",
            new=AsyncMock(),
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
    coordinator._lights["light.test"] = {CONF_LIGHT_ENTITY_ID: "light.test"}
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
    coordinator._lights["light.test"] = {CONF_LIGHT_ENTITY_ID: "light.test"}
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
    coordinator.light_controller.async_apply = AsyncMock()

    with (
        patch.object(coordinator, "_get_solar_events", return_value=make_solar_events()),
        patch.object(coordinator, "_get_capabilities", new=AsyncMock(return_value=capabilities)),
        patch.object(coordinator, "_build_decision", return_value=decision),
    ):
        await coordinator.async_refresh()

    coordinator.light_controller.async_apply.assert_awaited_once_with(decision)


@pytest.mark.asyncio
async def test_async_set_manual_control_marks_lights() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry())
    coordinator._lights["light.test"] = {CONF_LIGHT_ENTITY_ID: "light.test"}

    await coordinator.async_set_manual_control(["light.test"], True)
    manual_state = coordinator.manual_tracker.get_state("light.test")
    assert manual_state.brightness_manual is True
    assert manual_state.color_manual is True

    await coordinator.async_set_manual_control(["light.test"], False)
    reset_state = coordinator.manual_tracker.get_state("light.test")
    assert reset_state == ManualState()


@pytest.mark.asyncio
async def test_async_remove_light_cleans_up() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry())
    coordinator._lights["light.test"] = {CONF_LIGHT_ENTITY_ID: "light.test"}
    coordinator._sleep_modes["light.test"] = True
    unsubscribe = MagicMock()
    coordinator._state_unsubscribers["light.test"] = unsubscribe
    coordinator.capability_checker.update_from_attributes(
        "light.test",
        {"supported_color_modes": ["brightness"]},
    )
    coordinator.light_controller.set_workaround("light.test", WorkaroundType.NONE)

    await coordinator.async_remove_light("light.test")

    unsubscribe.assert_called_once_with()
    assert "light.test" not in coordinator._lights
    assert "light.test" not in coordinator._sleep_modes
    assert "light.test" not in coordinator._state_unsubscribers
    assert coordinator.capability_checker.get_cached("light.test") is None


@pytest.mark.asyncio
async def test_sleep_mode_set_and_applied() -> None:
    coordinator = AdaptiveLightingCoordinator(make_hass(), make_entry())
    coordinator._lights["light.test"] = {CONF_LIGHT_ENTITY_ID: "light.test"}
    coordinator.async_refresh = AsyncMock()

    await coordinator.set_sleep_mode("light.test", True)

    assert coordinator._sleep_modes["light.test"] is True
    coordinator.async_refresh.assert_awaited_once_with(["light.test"])
