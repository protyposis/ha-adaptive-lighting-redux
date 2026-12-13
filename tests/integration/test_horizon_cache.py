"""Exercise the PVGIS cache with real Home Assistant storage paths."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import partial
from unittest.mock import patch

import pytest
from freezegun import freeze_time
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.adaptive_lighting_redux import horizon_cache
from custom_components.adaptive_lighting_redux.const import CONF_SUNRISE_EVENT, DOMAIN
from custom_components.adaptive_lighting_redux.horizon import HorizonProfile, HorizonRequestError
from custom_components.adaptive_lighting_redux.sun_events import SunEventId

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
        with pytest.raises(HorizonRequestError, match="temporarily unavailable"):
            await cache.async_get_horizon(*_LOCATION)
        fetch.assert_awaited_once()

        await hass.config.async_update(elevation=123)
        await hass.async_block_till_done()
        assert await cache.async_get_horizon(*_LOCATION) == _PROFILE
        assert fetch.await_count == 2


async def test_visible_anchor_recovers_on_scheduled_retry(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, options={CONF_SUNRISE_EVENT: SunEventId.VISIBLE_SUNRISE.value})
    entry.add_to_hass(hass)
    attempted = asyncio.Event()
    responses: Iterator[HorizonProfile | HorizonRequestError] = iter(
        [HorizonRequestError("offline"), HorizonRequestError("still offline"), _PROFILE]
    )

    async def fetch_profile(*_args: object) -> HorizonProfile:
        attempted.set()
        response = next(responses)
        if isinstance(response, HorizonRequestError):
            raise response
        return response

    caplog.set_level(logging.DEBUG, logger=horizon_cache.__name__)
    with (
        freeze_time("2026-06-01 12:00:00") as freezer,
        patch.object(horizon_cache, "async_fetch_pvgis_horizon", side_effect=fetch_profile) as fetch,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await asyncio.wait_for(attempted.wait(), timeout=5)
        attempted.clear()
        assert fetch.await_count == 1
        controller = entry.runtime_data
        fallback = controller._solar_geometry.events
        assert fallback is not None and fallback.visible_sunrise is None
        interval = horizon_cache.HORIZON_RETRY_INTERVAL
        now = datetime.now(UTC) + interval
        assert (
            horizon_cache.__name__,
            logging.INFO,
            f"PVGIS horizon data is unavailable; using solar fallbacks. Next retry at "
            f"{dt_util.as_local(now).isoformat(timespec='seconds')}",
        ) in caplog.record_tuples
        freezer.move_to(now)
        async_fire_time_changed(hass, now)
        await asyncio.wait_for(attempted.wait(), timeout=5)
        attempted.clear()
        assert fetch.await_count == 2
        assert controller._solar_geometry.events is fallback
        assert (
            horizon_cache.__name__,
            logging.DEBUG,
            f"PVGIS horizon retry failed. Next retry at {dt_util.as_local(now + interval * 2).isoformat(timespec='seconds')}",
        ) in caplog.record_tuples

        freezer.move_to(now + interval)
        async_fire_time_changed(hass, now + interval)
        await hass.async_block_till_done()
        assert fetch.await_count == 2

        freezer.move_to(now + interval * 2)
        async_fire_time_changed(hass, now + interval * 2)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert fetch.await_count == 3
        assert controller._solar_geometry.events is fallback

        controller._async_handle_interval(dt_util.utcnow())
        await hass.async_block_till_done()
        updated = controller._solar_geometry.events
        assert updated is not None and updated.visible_sunrise is not None
        controller._async_handle_interval(dt_util.utcnow())
        await hass.async_block_till_done()
        assert controller._solar_geometry.events is updated
    assert sum("PVGIS horizon data is unavailable" in message for message in caplog.messages) == 1
    assert sum("PVGIS horizon data is available again" in message for message in caplog.messages) == 1
    assert caplog.messages.count("Fetching PVGIS horizon data") == 1
    assert caplog.messages.count("Retrying PVGIS horizon fetch") == 2
    assert sum("Scheduled PVGIS horizon retry" in message for message in caplog.messages) == 2


async def test_last_horizon_subscriber_cancels_the_scheduled_retry(hass: HomeAssistant) -> None:
    attempted = asyncio.Event()

    async def unavailable(*_args: object) -> HorizonProfile:
        attempted.set()
        raise HorizonRequestError("offline")

    cache = horizon_cache.get_horizon_cache(hass)
    with (
        freeze_time("2026-06-01 12:00:00") as freezer,
        patch.object(horizon_cache, "async_fetch_pvgis_horizon", side_effect=unavailable) as fetch,
    ):
        listeners: list[str] = []
        unsubscribe_first = cache.async_subscribe(*_LOCATION, lambda: listeners.append("first"))
        unsubscribe_second = cache.async_subscribe(*_LOCATION, lambda: listeners.append("second"))
        await asyncio.wait_for(attempted.wait(), timeout=5)
        fetch.assert_awaited_once()

        unsubscribe_first()
        assert cache._loads[_LOCATION].cancelling() == 0
        unsubscribe_second()
        await hass.async_block_till_done(wait_background_tasks=True)
        retry_at = datetime.now(UTC) + horizon_cache.HORIZON_RETRY_INTERVAL
        freezer.move_to(retry_at)
        async_fire_time_changed(hass, retry_at)
        await hass.async_block_till_done(wait_background_tasks=True)
        fetch.assert_awaited_once()
        assert not listeners
