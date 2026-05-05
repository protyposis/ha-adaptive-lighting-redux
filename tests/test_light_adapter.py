from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from adaptive_lighting_redux.const import WorkaroundType
from adaptive_lighting_redux.light_adapter import LightAdapter


def _make_hass() -> MagicMock:
    hass = MagicMock()
    hass.data = {}
    hass.services = MagicMock()
    hass.services.async_call = AsyncMock()
    return hass


def _install_plugin(controller: LightAdapter, entity_id: str) -> MagicMock:
    plugin = MagicMock()
    plugin.workaround_type = WorkaroundType.TRADFRI
    plugin.async_apply_initial = AsyncMock()
    plugin.async_apply_refresh = AsyncMock()
    controller._workarounds[entity_id] = plugin
    return plugin


@pytest.mark.asyncio
async def test_apply_turn_on_with_patch_initial_dispatches_to_initial() -> None:
    hass = _make_hass()
    controller = LightAdapter(hass)
    plugin = _install_plugin(controller, "light.ikea")

    await controller.async_apply_turn_on_with_patch(
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000},
        transition=10,
        was_off=True,
    )

    plugin.async_apply_initial.assert_awaited_once()
    plugin.async_apply_refresh.assert_not_awaited()
    args = plugin.async_apply_initial.await_args.args
    service_data = args[2]
    assert service_data == {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10}


@pytest.mark.asyncio
async def test_apply_turn_on_with_patch_refresh_dispatches_to_refresh() -> None:
    hass = _make_hass()
    controller = LightAdapter(hass)
    plugin = _install_plugin(controller, "light.ikea")

    await controller.async_apply_turn_on_with_patch(
        "light.ikea",
        {"brightness": 200},
        transition=5,
        was_off=False,
    )

    plugin.async_apply_refresh.assert_awaited_once()
    plugin.async_apply_initial.assert_not_awaited()


@pytest.mark.asyncio
async def test_apply_turn_on_with_patch_omits_missing_transition() -> None:
    hass = _make_hass()
    controller = LightAdapter(hass)
    plugin = _install_plugin(controller, "light.ikea")

    await controller.async_apply_turn_on_with_patch(
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000},
        transition=None,
        was_off=True,
    )

    plugin.async_apply_initial.assert_awaited_once()
    service_data = plugin.async_apply_initial.await_args.args[2]
    assert service_data == {"brightness": 200, "color_temp_kelvin": 4000}


def test_get_workaround_type_returns_none_for_unregistered() -> None:
    hass = _make_hass()
    controller = LightAdapter(hass)
    assert controller.get_workaround_type("light.unknown") == WorkaroundType.NONE


def test_get_workaround_type_returns_registered_type() -> None:
    hass = _make_hass()
    controller = LightAdapter(hass)
    controller.set_workaround("light.ikea", WorkaroundType.TRADFRI)
    assert controller.get_workaround_type("light.ikea") == WorkaroundType.TRADFRI
