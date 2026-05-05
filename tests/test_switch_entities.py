# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingTypeArgument=false, reportUntypedFunctionDecorator=false, reportUnusedCallResult=false, reportPrivateUsage=false
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.adaptive_lighting_redux.const import DOMAIN
from custom_components.adaptive_lighting_redux.switch import (
    _CONTROLLER_ENABLED_KEY,
    _LIGHT_ENABLED_KEY,
    ALControllerSwitch,
    ALLightSwitch,
    ALSleepModeSwitch,
)


def _hass(domain_data: dict | None = None) -> MagicMock:
    hass = MagicMock()
    hass.data = {DOMAIN: domain_data or {}}
    return hass


def _controller(entity_ids: list[str] | None = None) -> MagicMock:
    controller = MagicMock()
    controller.managed_entity_ids = entity_ids or []
    controller.notify_status_listeners = MagicMock()
    controller.set_sleep_mode = AsyncMock()
    controller.get_light = MagicMock(return_value=None)
    controller.dispatcher = MagicMock()
    controller.dispatcher.subscribe = MagicMock(return_value=MagicMock())
    return controller


def _entry(entry_id: str = "entry-1", title: str = "Test") -> MagicMock:
    entry = MagicMock()
    entry.entry_id = entry_id
    entry.title = title
    return entry


class TestALControllerSwitch:
    def _make(self, hass: MagicMock | None = None, entry_id: str = "entry-1") -> ALControllerSwitch:
        h = hass or _hass()
        entry = _entry(entry_id=entry_id)
        controller = _controller()
        entry.runtime_data = controller
        switch = ALControllerSwitch(h, entry)
        switch._hass = h
        return switch

    def test_is_on_default_true(self) -> None:
        switch = self._make()
        assert switch.is_on is True

    def test_is_on_false_when_disabled(self) -> None:
        hass = _hass({_CONTROLLER_ENABLED_KEY: {"entry-1": False}})
        switch = self._make(hass)
        assert switch.is_on is False

    @pytest.mark.asyncio
    async def test_turn_on_sets_enabled_and_notifies(self) -> None:
        hass = _hass({_CONTROLLER_ENABLED_KEY: {"entry-1": False}})
        entry = _entry()
        controller = _controller()
        entry.runtime_data = controller
        switch = ALControllerSwitch(hass, entry)
        switch._hass = hass
        switch.async_write_ha_state = MagicMock()

        await switch.async_turn_on()

        assert hass.data[DOMAIN][_CONTROLLER_ENABLED_KEY]["entry-1"] is True
        controller.notify_status_listeners.assert_called_once()

    @pytest.mark.asyncio
    async def test_turn_off_sets_disabled_and_notifies(self) -> None:
        hass = _hass()
        entry = _entry()
        controller = _controller()
        entry.runtime_data = controller
        switch = ALControllerSwitch(hass, entry)
        switch._hass = hass
        switch.async_write_ha_state = MagicMock()

        await switch.async_turn_off()

        assert hass.data[DOMAIN][_CONTROLLER_ENABLED_KEY]["entry-1"] is False
        controller.notify_status_listeners.assert_called_once()

    @pytest.mark.asyncio
    async def test_async_added_restores_on_state(self) -> None:
        hass = _hass()
        entry = _entry()
        controller = _controller()
        entry.runtime_data = controller
        switch = ALControllerSwitch(hass, entry)
        switch._hass = hass
        switch.async_write_ha_state = MagicMock()
        switch.async_get_last_state = AsyncMock(return_value=SimpleNamespace(state="on"))

        await switch.async_added_to_hass()

        assert hass.data[DOMAIN][_CONTROLLER_ENABLED_KEY]["entry-1"] is True

    @pytest.mark.asyncio
    async def test_async_added_restores_off_state(self) -> None:
        hass = _hass()
        entry = _entry()
        controller = _controller()
        entry.runtime_data = controller
        switch = ALControllerSwitch(hass, entry)
        switch._hass = hass
        switch.async_write_ha_state = MagicMock()
        switch.async_get_last_state = AsyncMock(return_value=SimpleNamespace(state="off"))

        await switch.async_added_to_hass()

        assert hass.data[DOMAIN][_CONTROLLER_ENABLED_KEY]["entry-1"] is False

    @pytest.mark.asyncio
    async def test_async_added_defaults_on_when_no_previous_state(self) -> None:
        hass = _hass()
        entry = _entry()
        controller = _controller()
        entry.runtime_data = controller
        switch = ALControllerSwitch(hass, entry)
        switch._hass = hass
        switch.async_write_ha_state = MagicMock()
        switch.async_get_last_state = AsyncMock(return_value=None)

        await switch.async_added_to_hass()

        assert hass.data[DOMAIN][_CONTROLLER_ENABLED_KEY]["entry-1"] is True


class TestALLightSwitch:
    def _make(self, hass: MagicMock | None = None, subentry_id: str = "sub-1") -> ALLightSwitch:
        h = hass or _hass()
        entry = _entry()
        controller = _controller()
        entry.runtime_data = controller
        switch = ALLightSwitch(hass=h, entry=entry, subentry_id=subentry_id, light_entity_id="light.test")
        switch._hass = h
        return switch

    def test_is_on_default_true(self) -> None:
        switch = self._make()
        assert switch.is_on is True

    def test_is_on_false_when_disabled(self) -> None:
        hass = _hass({_LIGHT_ENABLED_KEY: {"sub-1": False}})
        switch = self._make(hass)
        assert switch.is_on is False

    @pytest.mark.asyncio
    async def test_turn_on_enables_and_notifies(self) -> None:
        hass = _hass({_LIGHT_ENABLED_KEY: {"sub-1": False}})
        entry = _entry()
        controller = _controller()
        entry.runtime_data = controller
        switch = ALLightSwitch(hass=hass, entry=entry, subentry_id="sub-1", light_entity_id="light.test")
        switch._hass = hass
        switch.async_write_ha_state = MagicMock()

        await switch.async_turn_on()

        assert hass.data[DOMAIN][_LIGHT_ENABLED_KEY]["sub-1"] is True
        controller.notify_status_listeners.assert_called_once()

    @pytest.mark.asyncio
    async def test_turn_off_disables_and_notifies(self) -> None:
        hass = _hass()
        entry = _entry()
        controller = _controller()
        entry.runtime_data = controller
        switch = ALLightSwitch(hass=hass, entry=entry, subentry_id="sub-1", light_entity_id="light.test")
        switch._hass = hass
        switch.async_write_ha_state = MagicMock()

        await switch.async_turn_off()

        assert hass.data[DOMAIN][_LIGHT_ENABLED_KEY]["sub-1"] is False
        controller.notify_status_listeners.assert_called_once()


class TestALSleepModeSwitch:
    def _make(self, entity_ids: list[str] | None = None, any_sleep: bool = False) -> ALSleepModeSwitch:
        hass = _hass()
        entry = _entry()
        entity_ids = entity_ids or ["light.a", "light.b"]
        controller = _controller(entity_ids)

        if any_sleep:
            light_a = MagicMock()
            light_a.sleep_mode = True
            controller.get_light = MagicMock(side_effect=lambda eid: light_a if eid == "light.a" else None)
        else:
            controller.get_light = MagicMock(return_value=None)

        entry.runtime_data = controller
        switch = ALSleepModeSwitch(hass, entry)
        switch._hass = hass
        return switch

    def test_is_on_false_when_no_lights_in_sleep(self) -> None:
        switch = self._make(any_sleep=False)
        assert switch.is_on is False

    def test_is_on_true_when_any_light_in_sleep(self) -> None:
        switch = self._make(any_sleep=True)
        assert switch.is_on is True

    @pytest.mark.asyncio
    async def test_turn_on_sets_sleep_mode_for_all_lights(self) -> None:
        hass = _hass()
        entry = _entry()
        controller = _controller(["light.a", "light.b"])
        entry.runtime_data = controller
        switch = ALSleepModeSwitch(hass, entry)
        switch._hass = hass

        await switch.async_turn_on()

        assert controller.set_sleep_mode.await_count == 2
        controller.set_sleep_mode.assert_any_await("light.a", True)
        controller.set_sleep_mode.assert_any_await("light.b", True)

    @pytest.mark.asyncio
    async def test_turn_off_clears_sleep_mode_for_all_lights(self) -> None:
        hass = _hass()
        entry = _entry()
        controller = _controller(["light.a", "light.b"])
        entry.runtime_data = controller
        switch = ALSleepModeSwitch(hass, entry)
        switch._hass = hass

        await switch.async_turn_off()

        assert controller.set_sleep_mode.await_count == 2
        controller.set_sleep_mode.assert_any_await("light.a", False)
        controller.set_sleep_mode.assert_any_await("light.b", False)
