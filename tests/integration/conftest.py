from __future__ import annotations

import pytest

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
