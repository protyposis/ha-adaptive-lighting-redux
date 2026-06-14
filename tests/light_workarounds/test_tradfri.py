from __future__ import annotations

import pytest
from adaptive_lighting_redux.light_workarounds import TradfriWorkaround

from .helpers import make_hass


@pytest.mark.asyncio
async def test_tradfri_canonical_refresh_strips_user_transition() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(
        hass,
        "light.ikea",
        {"brightness": 180, "color_temp_kelvin": 4000, "transition": 45},
    )
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data["transition"] == 0
    assert data["brightness"] == 180
    assert data["color_temp_kelvin"] == 4000


@pytest.mark.asyncio
async def test_tradfri_canonical_refresh_strips_transition_with_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(hass, "light.ikea", {"brightness": 200, "transition": 30})
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data["transition"] == 0
    assert data["brightness"] == 200


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_two_step_when_transition_and_brightness() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {
        "entity_id": "light.ikea",
        "transition": 0,
        "brightness": 1,
    }
    assert calls[1][0][2] == {
        "entity_id": "light.ikea",
        "transition": 0,
        "color_temp_kelvin": 4000,
    }
    assert calls[2][0][2] == {"entity_id": "light.ikea", "transition": 10, "brightness": 200}


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_no_optimization_when_transition_zero() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
    )
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data["transition"] == 0
    assert data["brightness"] == 200
    assert data["color_temp_kelvin"] == 4000


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_color_only_uses_single_call() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"color_temp_kelvin": 4000, "transition": 10},
    )
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data == {"entity_id": "light.ikea", "color_temp_kelvin": 4000, "transition": 10}


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_brightness_only_uses_single_call() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "transition": 10},
    )
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data == {"entity_id": "light.ikea", "brightness": 200, "transition": 10}


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_without_transition_uses_two_step() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000},
    )
    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {
        "entity_id": "light.ikea",
        "transition": 0,
        "brightness": 1,
    }
    assert calls[1][0][2] == {
        "entity_id": "light.ikea",
        "transition": 0,
        "color_temp_kelvin": 4000,
    }
    third = calls[2][0][2]
    assert third == {"entity_id": "light.ikea", "brightness": 200}
    assert "transition" not in third
