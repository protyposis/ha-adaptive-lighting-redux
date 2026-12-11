from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path

from homeassistant.const import EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .horizon import (
    HorizonDataError,
    HorizonError,
    HorizonProfile,
    HorizonRequestError,
    async_fetch_pvgis_horizon,
    deserialize_horizon_profile,
    serialize_horizon_profile,
)

_LOGGER = logging.getLogger(__name__)

_HASS_DATA_KEY = "horizon_cache"
HORIZON_RETRY_INTERVAL = timedelta(minutes=15)
HORIZON_MAX_RETRY_INTERVAL = timedelta(hours=6)

type _CacheKey = tuple[float, float]


def _cache_key(latitude: float, longitude: float) -> _CacheKey:
    return round(latitude, 6), round(longitude, 6)


class HorizonCache:
    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._cache: dict[_CacheKey, HorizonProfile] = {}
        self._retry_after: dict[_CacheKey, tuple[datetime, timedelta]] = {}
        self._locks: dict[_CacheKey, asyncio.Lock] = {}
        self._listeners: dict[_CacheKey, set[Callable[[], None]]] = {}
        self._loads: dict[_CacheKey, asyncio.Task[None]] = {}
        self._unsub: Callable[[], None] | None = None

    def async_setup(self) -> None:
        self._unsub = self._hass.bus.async_listen(
            EVENT_CORE_CONFIG_UPDATE,
            self._async_handle_core_config_update,
        )

    def async_teardown(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        self._cancel_loads()
        self._listeners.clear()

    @callback
    def _async_handle_core_config_update(self, _event: Event[Mapping[str, object]]) -> None:
        self._cancel_loads()
        self._cache.clear()
        self._retry_after.clear()
        if self._listeners:
            self._start_load(self._hass.config.latitude, self._hass.config.longitude)

    def _cancel_loads(self) -> None:
        for task in self._loads.values():
            task.cancel()
        self._loads.clear()

    def _cache_file(self, key: _CacheKey) -> Path:
        return Path(self._hass.config.path(".storage", "adaptive_lighting_redux")) / f"pvgis_{key[0]}_{key[1]}.csv"

    @callback
    def async_subscribe(self, latitude: float, longitude: float, on_ready: Callable[[], None]) -> Callable[[], None]:
        """Load terrain in the background while a controller needs it."""
        key = _cache_key(latitude, longitude)
        listeners = self._listeners.setdefault(key, set())
        listeners.add(on_ready)
        self._start_load(latitude, longitude)

        @callback
        def unsubscribe() -> None:
            listeners.discard(on_ready)
            if not listeners:
                self._listeners.pop(key, None)
                if (task := self._loads.pop(key, None)) is not None:
                    task.cancel()

        return unsubscribe

    def _start_load(self, latitude: float, longitude: float) -> None:
        key = _cache_key(latitude, longitude)
        if key not in self._listeners or key in self._cache or key in self._loads:
            return
        self._loads[key] = self._hass.async_create_background_task(
            self._async_load(latitude, longitude), "Adaptive Lighting: load PVGIS horizon", eager_start=False
        )

    async def _async_load(self, latitude: float, longitude: float) -> None:
        key = _cache_key(latitude, longitude)
        while True:
            if (retry := self._retry_after.get(key)) is not None and dt_util.utcnow() < retry[0]:
                await self._async_wait_for_retry(retry[0])
            try:
                await self.async_get_horizon(latitude, longitude)
            except HorizonError:
                continue
            return

    async def _async_wait_for_retry(self, retry_at: datetime) -> None:
        ready = self._hass.loop.create_future()

        @callback
        def retry(_now: datetime) -> None:
            if not ready.done():
                ready.set_result(None)

        unsubscribe = async_track_point_in_time(self._hass, retry, retry_at)
        _LOGGER.debug("Scheduled PVGIS horizon retry for %s", dt_util.as_local(retry_at).isoformat(timespec="seconds"))
        try:
            await ready
        finally:
            unsubscribe()

    def get_cached_horizon(self, latitude: float, longitude: float) -> HorizonProfile | None:
        """Return the in-memory horizon without waiting on a pending fetch."""
        return self._cache.get(_cache_key(latitude, longitude))

    async def async_get_horizon(self, latitude: float, longitude: float, *, cache_only: bool = False) -> HorizonProfile:
        key = _cache_key(latitude, longitude)

        if key in self._cache:
            return self._cache[key]

        if key not in self._locks:
            self._locks[key] = asyncio.Lock()

        async with self._locks[key]:
            if key in self._cache:
                return self._cache[key]
            retry = self._retry_after.get(key)
            if not cache_only and retry is not None and dt_util.utcnow() < retry[0]:
                raise HorizonRequestError("PVGIS horizon is temporarily unavailable.")

            cache_file = self._cache_file(key)
            try:
                profile = await self._hass.async_add_executor_job(self._read_cache_file, cache_file)
            except HorizonDataError, OSError, UnicodeError:
                _LOGGER.debug("Horizon disk cache unreadable")
                profile = None
            if profile is None:
                if cache_only:
                    raise HorizonDataError("No readable cached PVGIS horizon profile for this location.")
                profile = await self._async_fetch_profile(key, latitude, longitude, cache_file)
            if self._retry_after.pop(key, None) is not None:
                _LOGGER.info("PVGIS horizon data is available again")
            self._cache[key] = profile
            for listener in tuple(self._listeners.get(key, ())):
                listener()
            return profile

    async def _async_fetch_profile(
        self, key: _CacheKey, latitude: float, longitude: float, cache_file: Path
    ) -> HorizonProfile:
        previous = self._retry_after.get(key)
        _LOGGER.debug("Fetching PVGIS horizon data" if previous is None else "Retrying PVGIS horizon fetch")
        try:
            profile = await async_fetch_pvgis_horizon(async_get_clientsession(self._hass), latitude, longitude)
        except HorizonRequestError, HorizonDataError:
            interval = HORIZON_RETRY_INTERVAL if previous is None else min(previous[1] * 2, HORIZON_MAX_RETRY_INTERVAL)
            retry_at = dt_util.utcnow() + interval
            self._retry_after[key] = (retry_at, interval)
            local_retry = dt_util.as_local(retry_at).isoformat(timespec="seconds")
            if previous is None:
                _LOGGER.info(
                    "PVGIS horizon data is unavailable; using solar fallbacks. Next retry at %s",
                    local_retry,
                )
            else:
                _LOGGER.debug("PVGIS horizon retry failed. Next retry at %s", local_retry)
            raise

        try:
            await self._hass.async_add_executor_job(self._write_cache_file, cache_file, profile)
        except OSError:
            _LOGGER.debug("Could not write horizon disk cache")
        _LOGGER.debug("Fetched PVGIS horizon data")
        return profile

    @staticmethod
    def _read_cache_file(cache_file: Path) -> HorizonProfile | None:
        try:
            return deserialize_horizon_profile(cache_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    @staticmethod
    def _write_cache_file(cache_file: Path, profile: HorizonProfile) -> None:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(serialize_horizon_profile(profile), encoding="utf-8")


def get_horizon_cache(hass: HomeAssistant) -> HorizonCache:
    store = hass.data.setdefault(DOMAIN, {})
    cache = store.get(_HASS_DATA_KEY)
    if not isinstance(cache, HorizonCache):
        cache = HorizonCache(hass)
        cache.async_setup()
        store[_HASS_DATA_KEY] = cache
    return cache


def teardown_horizon_cache(hass: HomeAssistant) -> None:
    store = hass.data.get(DOMAIN, {})
    cache = store.get(_HASS_DATA_KEY)
    if isinstance(cache, HorizonCache):
        cache.async_teardown()
        store.pop(_HASS_DATA_KEY, None)
