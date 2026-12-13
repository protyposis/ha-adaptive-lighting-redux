"""Terrain horizon lookup and visible sunrise/sunset calculations."""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import aiohttp
import attr
from astral import Observer
from astral.sun import azimuth, elevation, sunrise, sunset

PVGIS_PRINTHORIZON_URL = "https://re.jrc.ec.europa.eu/api/v5_3/printhorizon"
_PVGIS_TIMEOUT_SECONDS = 5


class HorizonError(Exception):
    """Base class for horizon lookup/calculation errors."""


class HorizonRequestError(HorizonError):
    """Raised when the PVGIS request fails."""


class HorizonDataError(HorizonError):
    """Raised when PVGIS returns no usable horizon data."""


@dataclass(frozen=True)
class HorizonProfile:
    """Terrain horizon profile using compass azimuth degrees."""

    azimuths_deg: tuple[float, ...]
    heights_deg: tuple[float, ...]


@dataclass(frozen=True)
class VisibleSunEvent:
    """Terrain-adjusted visible sun event details."""

    ideal_time: datetime | None
    ideal_azimuth_deg: float | None
    ideal_solar_elevation_deg: float | None
    ideal_horizon_height_deg: float | None
    visible_time: datetime | None
    visible_azimuth_deg: float | None
    visible_solar_elevation_deg: float | None
    horizon_height_deg: float | None
    precision_seconds: int


@dataclass(frozen=True)
class VisibleSunEvents:
    """Terrain-adjusted sunrise and sunset for one day."""

    sunrise: VisibleSunEvent
    sunset: VisibleSunEvent


def _pvgis_azimuth_to_compass_deg(pvgis_azimuth_deg: float) -> float:
    """Convert PVGIS horizon azimuth convention to compass azimuth."""

    return (180.0 + pvgis_azimuth_deg) % 360.0


async def async_fetch_pvgis_horizon(
    session: aiohttp.ClientSession,
    latitude: float,
    longitude: float,
    timeout_seconds: int = _PVGIS_TIMEOUT_SECONDS,
) -> HorizonProfile:
    """Fetch PVGIS terrain horizon data for one location (async)."""

    params: dict[str, str | float] = {"lat": latitude, "lon": longitude, "outputformat": "csv"}
    timeout = attr.evolve(aiohttp.ClientTimeout(), total=timeout_seconds)

    try:
        async with session.get(PVGIS_PRINTHORIZON_URL, params=params, timeout=timeout) as response:
            if response.status < 200 or response.status >= 300:
                raise HorizonRequestError(f"PVGIS returned HTTP status {response.status}.")
            raw = await response.read()
    except TimeoutError as exc:
        raise HorizonRequestError(f"PVGIS horizon request timed out after {timeout_seconds} seconds.") from exc
    except aiohttp.ClientResponseError as exc:
        raise HorizonRequestError(f"PVGIS horizon request failed with HTTP {exc.status}: {exc.message}") from exc
    except aiohttp.ClientError as exc:
        raise HorizonRequestError(f"PVGIS horizon request failed: {exc}") from exc

    return _parse_pvgis_response(raw)


def _parse_pvgis_response(raw: bytes) -> HorizonProfile:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HorizonDataError("PVGIS returned data that is not valid UTF-8.") from exc

    azimuths: list[float] = []
    heights: list[float] = []
    reader = csv.reader(io.StringIO(text), delimiter="\t")

    for row in reader:
        values = [value.strip() for value in row if value.strip()]
        if len(values) < 2:
            continue
        try:
            raw_azimuth = float(values[0])
            horizon_height = float(values[1])
        except ValueError:
            continue

        compass_azimuth = _pvgis_azimuth_to_compass_deg(raw_azimuth)
        if math.isfinite(compass_azimuth) and math.isfinite(horizon_height):
            azimuths.append(compass_azimuth)
            heights.append(horizon_height)

    if not azimuths:
        raise HorizonDataError(
            "PVGIS returned no usable horizon rows. "
            "The location may be unsupported, or the API response format may have changed."
        )
    if len(azimuths) < 8:
        raise HorizonDataError(f"PVGIS returned only {len(azimuths)} usable horizon points.")

    pairs = _unique_sorted_pairs(zip(azimuths, heights, strict=True))
    return HorizonProfile(
        azimuths_deg=tuple(pair[0] for pair in pairs),
        heights_deg=tuple(pair[1] for pair in pairs),
    )


def serialize_horizon_profile(profile: HorizonProfile) -> str:
    lines = [f"{az:.6f}\t{h:.6f}" for az, h in zip(profile.azimuths_deg, profile.heights_deg, strict=True)]
    return "\n".join(lines)


def deserialize_horizon_profile(text: str) -> HorizonProfile:
    azimuths: list[float] = []
    heights: list[float] = []
    for line in text.splitlines():
        parts = line.strip().split("\t")
        if len(parts) < 2:
            continue
        try:
            azimuths.append(float(parts[0]))
            heights.append(float(parts[1]))
        except ValueError:
            continue
    if len(azimuths) < 2:
        raise HorizonDataError("Cache file contains fewer than 2 valid horizon points.")
    return HorizonProfile(azimuths_deg=tuple(azimuths), heights_deg=tuple(heights))


def interpolate_horizon_height(sun_azimuth_deg: float, horizon: HorizonProfile) -> float:
    """Interpolate terrain horizon height for a compass solar azimuth."""

    azimuths = horizon.azimuths_deg
    heights = horizon.heights_deg

    if len(azimuths) != len(heights):
        raise ValueError("Horizon azimuth and height arrays must have equal length.")
    if len(azimuths) < 2:
        raise ValueError("At least two horizon points are required.")

    target = sun_azimuth_deg % 360.0
    for i in range(len(azimuths) - 1):
        az1 = azimuths[i]
        az2 = azimuths[i + 1]
        if az1 <= target <= az2:
            return _interpolate(target, az1, heights[i], az2, heights[i + 1])

    az1 = azimuths[-1]
    az2 = azimuths[0] + 360.0
    if target < azimuths[0]:
        target += 360.0
    return _interpolate(target, az1, heights[-1], az2, heights[0])


def visible_sun_events_from_horizon(
    latitude: float,
    longitude: float,
    day: date,
    timezone_name: str,
    horizon: HorizonProfile,
    step_seconds: int = 60,
) -> VisibleSunEvents:
    """Calculate visible sunrise and sunset using Astral plus terrain horizon."""

    observer = Observer(latitude=latitude, longitude=longitude)
    tz = ZoneInfo(timezone_name)
    sunrise_event = _visible_event_from_horizon(
        observer=observer,
        day=day,
        tz=tz,
        horizon=horizon,
        ideal_fn=sunrise,
        crossing="rising",
        search_before=timedelta(minutes=30),
        search_after=timedelta(hours=3),
        step_seconds=step_seconds,
    )
    sunset_event = _visible_event_from_horizon(
        observer=observer,
        day=day,
        tz=tz,
        horizon=horizon,
        ideal_fn=sunset,
        crossing="setting",
        search_before=timedelta(hours=3),
        search_after=timedelta(minutes=30),
        step_seconds=step_seconds,
    )
    return VisibleSunEvents(sunrise=sunrise_event, sunset=sunset_event)


async def async_visible_sun_events(
    session: aiohttp.ClientSession,
    latitude: float,
    longitude: float,
    day: date,
    timezone_name: str,
    step_seconds: int = 60,
    timeout_seconds: int = _PVGIS_TIMEOUT_SECONDS,
) -> tuple[VisibleSunEvents, HorizonProfile]:
    """Fetch PVGIS horizon and calculate visible sunrise and sunset (async)."""

    horizon = await async_fetch_pvgis_horizon(
        session, latitude=latitude, longitude=longitude, timeout_seconds=timeout_seconds
    )
    events = visible_sun_events_from_horizon(
        latitude=latitude,
        longitude=longitude,
        day=day,
        timezone_name=timezone_name,
        horizon=horizon,
        step_seconds=step_seconds,
    )
    return events, horizon


def _visible_event_from_horizon(
    *,
    observer: Observer,
    day: date,
    tz: ZoneInfo,
    horizon: HorizonProfile,
    ideal_fn: Callable[..., datetime],
    crossing: str,
    search_before: timedelta,
    search_after: timedelta,
    step_seconds: int,
) -> VisibleSunEvent:
    if step_seconds <= 0:
        raise ValueError("step_seconds must be positive.")

    try:
        ideal_time = ideal_fn(observer, date=day, tzinfo=tz)
    except ValueError:
        return VisibleSunEvent(
            ideal_time=None,
            ideal_azimuth_deg=None,
            ideal_solar_elevation_deg=None,
            ideal_horizon_height_deg=None,
            visible_time=None,
            visible_azimuth_deg=None,
            visible_solar_elevation_deg=None,
            horizon_height_deg=None,
            precision_seconds=step_seconds,
        )
    except Exception as exc:
        raise HorizonError(f"Could not calculate ideal {crossing} sun event for {day}.") from exc

    ideal_azimuth = float(azimuth(observer, ideal_time))
    ideal_elevation = float(elevation(observer, ideal_time))
    ideal_horizon = interpolate_horizon_height(ideal_azimuth, horizon)

    start_time = ideal_time - search_before
    end_time = ideal_time + search_after
    previous_time: datetime | None = None
    previous_margin: float | None = None
    previous_above: bool | None = None
    t = start_time

    while t <= end_time:
        margin = _solar_horizon_margin(observer, t, horizon)
        above = margin > 0.0
        crossed = previous_time is not None and (
            (crossing == "rising" and previous_above is False and above is True)
            or (crossing == "setting" and previous_above is True and above is False)
        )

        if crossed:
            if previous_time is None:
                raise HorizonError("Visible sun-event crossing was detected without a previous sample.")
            visible_time = _interpolate_crossing_time(previous_time, previous_margin, t, margin)
            visible_azimuth = float(azimuth(observer, visible_time))
            visible_elevation = float(elevation(observer, visible_time))
            horizon_height = interpolate_horizon_height(visible_azimuth, horizon)
            return VisibleSunEvent(
                ideal_time=ideal_time,
                ideal_azimuth_deg=ideal_azimuth,
                ideal_solar_elevation_deg=ideal_elevation,
                ideal_horizon_height_deg=ideal_horizon,
                visible_time=visible_time,
                visible_azimuth_deg=visible_azimuth,
                visible_solar_elevation_deg=visible_elevation,
                horizon_height_deg=horizon_height,
                precision_seconds=step_seconds,
            )

        previous_time = t
        previous_margin = margin
        previous_above = above
        t += timedelta(seconds=step_seconds)

    return VisibleSunEvent(
        ideal_time=ideal_time,
        ideal_azimuth_deg=ideal_azimuth,
        ideal_solar_elevation_deg=ideal_elevation,
        ideal_horizon_height_deg=ideal_horizon,
        visible_time=None,
        visible_azimuth_deg=None,
        visible_solar_elevation_deg=None,
        horizon_height_deg=None,
        precision_seconds=step_seconds,
    )


def _solar_horizon_margin(observer: Observer, moment: datetime, horizon: HorizonProfile) -> float:
    sun_azimuth = float(azimuth(observer, moment))
    sun_elevation = float(elevation(observer, moment))
    horizon_height = interpolate_horizon_height(sun_azimuth, horizon)
    return sun_elevation - horizon_height


def _interpolate_crossing_time(
    previous_time: datetime,
    previous_margin: float | None,
    current_time: datetime,
    current_margin: float,
) -> datetime:
    if previous_margin is not None and previous_margin != current_margin:
        fraction = previous_margin / (previous_margin - current_margin)
        fraction = min(1.0, max(0.0, fraction))
    else:
        fraction = 1.0
    return previous_time + (current_time - previous_time) * fraction


def _interpolate(target: float, x1: float, y1: float, x2: float, y2: float) -> float:
    if x2 == x1:
        return y1
    fraction = (target - x1) / (x2 - x1)
    return y1 + fraction * (y2 - y1)


def _unique_sorted_pairs(pairs: Iterable[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    unique: dict[float, float] = {}
    for azimuth_deg, height_deg in pairs:
        unique.setdefault(azimuth_deg, height_deg)
    return tuple(sorted(unique.items(), key=lambda item: item[0]))
