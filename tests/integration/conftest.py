from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.adaptive_lighting_redux.const import DOMAIN, ENTRY_TYPE_SIMULATED
from custom_components.adaptive_lighting_redux.horizon import HorizonRequestError

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations) -> None:
    return


@pytest.fixture(autouse=True)
def block_pvgis_horizon_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    async def raise_unavailable(*args: object, **kwargs: object) -> None:
        raise HorizonRequestError("PVGIS disabled in integration tests.")

    monkeypatch.setattr(
        "custom_components.adaptive_lighting_redux.horizon_cache.async_fetch_pvgis_horizon", raise_unavailable
    )


@pytest.fixture(autouse=True)
async def unload_al_entries(hass: HomeAssistant, request: pytest.FixtureRequest) -> AsyncIterator[None]:
    request.getfixturevalue("verify_cleanup")
    yield
    await hass.async_block_till_done()
    for entry in list(hass.config_entries.async_entries(DOMAIN)):
        if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
            continue
        if entry.state != ConfigEntryState.LOADED:
            continue
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
