from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import patch

import pytest

from custom_components.adaptive_lighting_redux.light_workarounds import TradfriWorkaround

from .helpers import make_hass


@pytest.fixture
def no_split_sleep() -> Iterator[None]:
    with patch(
        "custom_components.adaptive_lighting_redux.light_workarounds._helpers._async_sleep",
        return_value=None,
    ):
        yield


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
async def test_tradfri_canonical_initial_split_when_transition_and_both_attributes(
    no_split_sleep: None,
) -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {
        "entity_id": "light.ikea",
        "transition": 5,
        "brightness": 200,
    }
    assert calls[1][0][2] == {
        "entity_id": "light.ikea",
        "transition": 5,
        "color_temp_kelvin": 4000,
    }


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_no_split_when_transition_zero() -> None:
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
async def test_tradfri_canonical_initial_without_transition_uses_single_call() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000},
    )
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data == {
        "entity_id": "light.ikea",
        "brightness": 200,
        "color_temp_kelvin": 4000,
    }
