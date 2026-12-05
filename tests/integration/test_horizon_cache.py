"""Exercise the PVGIS cache with real Home Assistant storage paths."""

from __future__ import annotations

import asyncio
from functools import partial
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.adaptive_lighting_redux import horizon_cache
from custom_components.adaptive_lighting_redux.horizon import HorizonProfile, HorizonRequestError

_LOCATION = (52.0, 4.0)
_PROFILE = HorizonProfile((0.0, 180.0), (1.0, 2.0))


async def test_horizon_cache_reuses_inflight_and_persisted_fetch(hass: HomeAssistant) -> None:
    cache = horizon_cache.get_horizon_cache(hass)
    with patch.object(horizon_cache, "async_fetch_pvgis_horizon", return_value=_PROFILE) as fetch:
        first, second = await asyncio.gather(cache.async_get_horizon(*_LOCATION), cache.async_get_horizon(*_LOCATION))
        assert first == second == _PROFILE
        assert await cache.async_get_horizon(*_LOCATION) == _PROFILE
        fetch.assert_awaited_once()

        horizon_cache.teardown_horizon_cache(hass)
        assert await horizon_cache.get_horizon_cache(hass).async_get_horizon(*_LOCATION) == _PROFILE
        fetch.assert_awaited_once()


async def test_horizon_cache_uses_fresh_profile_if_disk_cache_fails(hass: HomeAssistant) -> None:
    cache = horizon_cache.get_horizon_cache(hass)
    cache_file = cache._cache_file(_LOCATION)
    await hass.async_add_executor_job(partial(cache_file.parent.mkdir, parents=True, exist_ok=True))
    await hass.async_add_executor_job(cache_file.write_text, "broken cache data")

    with (
        patch.object(horizon_cache, "async_fetch_pvgis_horizon", return_value=_PROFILE) as fetch,
        patch.object(horizon_cache.HorizonCache, "_write_cache_file", side_effect=OSError("disk full")) as write,
    ):
        assert await cache.async_get_horizon(*_LOCATION) == _PROFILE
        assert await cache.async_get_horizon(*_LOCATION) == _PROFILE
        fetch.assert_awaited_once()
        write.assert_called_once_with(cache_file, _PROFILE)


async def test_horizon_cache_retries_after_core_config_update(hass: HomeAssistant) -> None:
    cache = horizon_cache.get_horizon_cache(hass)
    with patch.object(
        horizon_cache, "async_fetch_pvgis_horizon", side_effect=[HorizonRequestError("PVGIS offline"), _PROFILE]
    ) as fetch:
        with pytest.raises(HorizonRequestError, match="PVGIS offline"):
            await cache.async_get_horizon(*_LOCATION)
        with pytest.raises(HorizonRequestError, match="previously marked unavailable"):
            await cache.async_get_horizon(*_LOCATION)
        fetch.assert_awaited_once()

        await hass.config.async_update(elevation=123)
        await hass.async_block_till_done()
        assert await cache.async_get_horizon(*_LOCATION) == _PROFILE
        assert fetch.await_count == 2
