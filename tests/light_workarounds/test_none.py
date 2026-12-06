from __future__ import annotations

import pytest

from custom_components.adaptive_lighting_redux.light_workarounds import NoWorkaround

from .helpers import make_hass


@pytest.mark.asyncio
async def test_no_workaround_refresh_single_call() -> None:
    hass = make_hass()
    plugin = NoWorkaround()
    await plugin.async_apply_refresh(hass, "light.test", {"brightness": 200, "color_temp_kelvin": 3000})
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.test", "brightness": 200, "color_temp_kelvin": 3000},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_no_workaround_initial_single_call() -> None:
    hass = make_hass()
    plugin = NoWorkaround()
    await plugin.async_apply_initial(
        hass, "light.test", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 5}
    )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.test", "brightness": 200, "color_temp_kelvin": 3000, "transition": 5},
        blocking=False,
    )
