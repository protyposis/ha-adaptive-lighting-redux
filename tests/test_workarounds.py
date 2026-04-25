"""Unit tests for workaround plugins — uses simple async mocks, no HA needed."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from adaptive_lighting.const import WorkaroundType
from adaptive_lighting.workarounds import (
    DeconzIkeaWorkaround,
    NoWorkaround,
    TradfriWorkaround,
    get_workaround,
)


def make_hass() -> MagicMock:
    """Create a minimal mock hass with services.async_call."""
    hass = MagicMock()
    hass.services = MagicMock()
    hass.services.async_call = AsyncMock()
    return hass


# ── NoWorkaround ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_no_workaround_single_call() -> None:
    hass = make_hass()
    plugin = NoWorkaround()
    await plugin.async_apply(hass, "light.test", {"brightness": 200, "color_temp_kelvin": 3000})
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.test", "brightness": 200, "color_temp_kelvin": 3000},
        blocking=False,
    )


# ── TradfriWorkaround ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_tradfri_splits_brightness_and_color() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply(
        hass,
        "light.ikea",
        {"brightness": 180, "color_temp_kelvin": 4000, "transition": 1},
    )
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    # First call: brightness
    first_data = calls[0][0][2]
    assert "brightness" in first_data
    assert "color_temp_kelvin" not in first_data
    # Second call: color
    second_data = calls[1][0][2]
    assert "color_temp_kelvin" in second_data
    assert "brightness" not in second_data


@pytest.mark.asyncio
async def test_tradfri_no_split_when_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply(hass, "light.ikea", {"brightness": 180})
    hass.services.async_call.assert_called_once()


@pytest.mark.asyncio
async def test_tradfri_no_split_when_only_color() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply(hass, "light.ikea", {"color_temp_kelvin": 4000})
    hass.services.async_call.assert_called_once()


# ── DeconzIkeaWorkaround ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_deconz_ikea_injects_transition_zero() -> None:
    hass = make_hass()
    plugin = DeconzIkeaWorkaround()
    await plugin.async_apply(hass, "light.ikea", {"brightness": 200})
    called_data = hass.services.async_call.call_args[0][2]
    assert called_data["transition"] == 0


# ── get_workaround registry ───────────────────────────────────────────────────


def test_get_workaround_none() -> None:
    plugin = get_workaround(WorkaroundType.NONE)
    assert isinstance(plugin, NoWorkaround)


def test_get_workaround_tradfri() -> None:
    plugin = get_workaround(WorkaroundType.TRADFRI)
    assert isinstance(plugin, TradfriWorkaround)


def test_get_workaround_deconz() -> None:
    plugin = get_workaround(WorkaroundType.DECONZ_IKEA)
    assert isinstance(plugin, DeconzIkeaWorkaround)
