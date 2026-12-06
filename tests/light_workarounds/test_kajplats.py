from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from custom_components.adaptive_lighting_redux.light_workarounds.kajplats import KajplatsWorkaround

from .helpers import make_hass


@pytest.mark.asyncio
async def test_kajplats_initial_ramps_non_color_data_then_snaps_color_with_T() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    await wa.async_apply_initial(hass, "light.x", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 1})
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {"entity_id": "light.x", "brightness": 200, "transition": 1}
    assert calls[1][0][2] == {"entity_id": "light.x", "transition": 0, "color_temp_kelvin": 3000}


@pytest.mark.asyncio
async def test_kajplats_initial_brightness_only_uses_single_ramp() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    await wa.async_apply_initial(hass, "light.x", {"brightness": 200, "transition": 1})
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.x", "brightness": 200, "transition": 1},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_kajplats_initial_color_only_turns_on_then_snaps_color() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    await wa.async_apply_initial(hass, "light.x", {"color_temp_kelvin": 3000, "transition": 1})
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {"entity_id": "light.x", "transition": 1}
    assert calls[1][0][2] == {"entity_id": "light.x", "transition": 0, "color_temp_kelvin": 3000}


@pytest.mark.asyncio
async def test_kajplats_initial_single_call_when_T_zero() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await wa.async_apply_initial(hass, "light.x", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 0})
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.x", "brightness": 200, "color_temp_kelvin": 3000, "transition": 0},
        blocking=False,
    )
    mock_sleep.assert_not_called()


@pytest.mark.asyncio
async def test_kajplats_refresh_splits_T_half_with_delay() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=50)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await wa.async_apply_refresh(hass, "light.x", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 1})
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2]["transition"] == pytest.approx(0.5)
    assert calls[1][0][2]["transition"] == pytest.approx(0.5)
    mock_sleep.assert_called_once_with(pytest.approx(0.55))


@pytest.mark.asyncio
async def test_kajplats_refresh_collapses_when_T_zero() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await wa.async_apply_refresh(hass, "light.x", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 0})
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data.get("brightness") == 200
    assert data.get("color_temp_kelvin") == 3000
    assert data["transition"] == 0
    mock_sleep.assert_not_called()
