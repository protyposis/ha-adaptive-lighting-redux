from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from adaptive_lighting_redux.light_workarounds import TradfriZ2MWorkaround

from .helpers import make_hass


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_splits_brightness_and_color() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=50)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await plugin.async_apply_refresh(
            hass,
            "light.ikea",
            {"brightness": 180, "color_temp_kelvin": 4000, "transition": 1},
        )
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    first_data = calls[0][0][2]
    assert "brightness" in first_data
    assert "color_temp_kelvin" not in first_data
    assert first_data["transition"] == pytest.approx(0.5)
    second_data = calls[1][0][2]
    assert "color_temp_kelvin" in second_data
    assert "brightness" not in second_data
    assert second_data["transition"] == pytest.approx(0.5)
    mock_sleep.assert_called_once_with(pytest.approx(0.55))


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_no_split_when_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(hass, "light.ikea", {"brightness": 180})
    hass.services.async_call.assert_called_once()


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_no_split_when_only_color() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(hass, "light.ikea", {"color_temp_kelvin": 4000})
    hass.services.async_call.assert_called_once()


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_collapses_when_transition_zero() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
        )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.ikea", "brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
        blocking=False,
    )
    mock_sleep.assert_not_called()


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_no_optimization_when_no_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 1
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data["color_temp_kelvin"] == 4000
    assert data["transition"] == 10


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_without_transition_uses_three_call_sequence() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000},
    )
    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list

    first = calls[0][0][2]
    assert first == {"entity_id": "light.ikea", "transition": 0, "brightness": 1}

    second = calls[1][0][2]
    assert second == {"entity_id": "light.ikea", "transition": 0, "color_temp_kelvin": 4000}

    third = calls[2][0][2]
    assert third == {"entity_id": "light.ikea", "brightness": 200}
    assert "transition" not in third


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_three_call_sequence_when_transition_and_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list

    first = calls[0][0][2]
    assert first == {"entity_id": "light.ikea", "transition": 0, "brightness": 1}

    second = calls[1][0][2]
    assert second == {"entity_id": "light.ikea", "transition": 0, "color_temp_kelvin": 4000}

    third = calls[2][0][2]
    assert third == {"entity_id": "light.ikea", "transition": 10, "brightness": 200}


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_single_call_when_transition_and_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "transition": 10},
    )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.ikea", "brightness": 200, "transition": 10},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_preserves_total_wall_time() -> None:
    for t in [0.5, 1, 2, 4.9, 10]:
        hass = make_hass()
        plugin = TradfriZ2MWorkaround(split_delay_ms=50)
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await plugin.async_apply_refresh(
                hass,
                "light.ikea",
                {"brightness": 180, "color_temp_kelvin": 4000, "transition": t},
            )
        calls = hass.services.async_call.call_args_list
        assert calls[0][0][2]["transition"] == pytest.approx(t / 2), f"T={t}: first half wrong"
        assert calls[1][0][2]["transition"] == pytest.approx(t / 2), f"T={t}: second half wrong"
        mock_sleep.assert_called_once_with(pytest.approx(t / 2 + 0.05))


@pytest.mark.asyncio
async def test_tradfri_z2m_split_delay_is_applied() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=10)
    await plugin.async_apply_refresh(
        hass,
        "light.ikea",
        {"brightness": 180, "color_temp_kelvin": 4000, "transition": 1},
    )
    assert hass.services.async_call.call_count == 2
