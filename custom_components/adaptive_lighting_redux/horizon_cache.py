from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from pathlib import Path

from homeassistant.const import EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN
from .horizon import (
    HorizonDataError,
    HorizonProfile,
    HorizonRequestError,
    async_fetch_pvgis_horizon,
    deserialize_horizon_profile,
    serialize_horizon_profile,
)

_LOGGER = logging.getLogger(__name__)

_HASS_DATA_KEY = "horizon_cache"

type _CacheKey = tuple[float, float]


class HorizonCache:
    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._cache: dict[_CacheKey, HorizonProfile] = {}
        self._unavailable: set[_CacheKey] = set()
        self._locks: dict[_CacheKey, asyncio.Lock] = {}
        self._unsub: object | None = None

    def async_setup(self) -> None:
        self._unsub = self._hass.bus.async_listen(
            EVENT_CORE_CONFIG_UPDATE,
            self._async_handle_core_config_update,
        )

    def async_teardown(self) -> None:
        if self._unsub is not None:
            self._unsub()  # type: ignore[operator]
            self._unsub = None

    def _async_handle_core_config_update(self, _event: Event[Mapping[str, object]]) -> None:
        self._cache.clear()
        self._unavailable.clear()

    def _cache_file(self, key: _CacheKey) -> Path:
        return Path(self._hass.config.path(".storage", "adaptive_lighting_redux")) / f"pvgis_{key[0]}_{key[1]}.csv"

    async def async_get_horizon(self, latitude: float, longitude: float, *, cache_only: bool = False) -> HorizonProfile:
        key: _CacheKey = (round(latitude, 6), round(longitude, 6))

        if key in self._cache:
            return self._cache[key]

        if key not in self._locks:
            self._locks[key] = asyncio.Lock()

        async with self._locks[key]:
            if key in self._cache:
                return self._cache[key]
            if not cache_only and key in self._unavailable:
                raise HorizonRequestError("PVGIS horizon previously marked unavailable for this location.")

            cache_file = self._cache_file(key)
            if cache_file.exists():
                try:
                    text = await self._hass.async_add_executor_job(cache_file.read_text, "utf-8")
                    profile = deserialize_horizon_profile(text)
                    self._cache[key] = profile
                    return profile
                except HorizonDataError, OSError:
                    _LOGGER.debug("Horizon disk cache unreadable: %s", cache_file)

            if cache_only:
                raise HorizonDataError("No readable cached PVGIS horizon profile for this location.")

            try:
                session = async_get_clientsession(self._hass)
                profile = await async_fetch_pvgis_horizon(session, latitude, longitude)
            except HorizonRequestError:
                self._unavailable.add(key)
                raise

            try:
                await self._hass.async_add_executor_job(self._write_cache_file, cache_file, profile)
            except OSError:
                _LOGGER.debug("Could not write horizon disk cache: %s", cache_file)

            self._cache[key] = profile
            return profile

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
