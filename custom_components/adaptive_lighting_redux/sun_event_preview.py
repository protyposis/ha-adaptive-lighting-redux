"""Build a markdown preview of today's sun events for the config flow.

Returns a localised markdown bullet list of every SunEventId in chronological
order with its time (HH:MM in HA timezone) and solar elevation in degrees.
All user-facing text is pulled from the integration translations
(`sun_event_preview` category for chrome, `selector.sunrise_event` /
`selector.sunset_event` options for event labels).

Used as a `description_placeholders` value injected into the daylight-section
description of the controller config flow. The PVGIS horizon profile is read
from the on-disk cache when available; if absent, callers are expected to
have triggered a background preload at integration startup so the cache is
warm by the time a user opens the flow.
"""

# pyright: reportMissingImports=false
from __future__ import annotations

import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import elevation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .event_resolver import _compute_primitive
from .horizon import HorizonError, visible_sun_events_from_horizon
from .horizon_cache import get_horizon_cache
from .sun_events import (
    EVENING_EVENTS,
    EVENING_EVENTS_CHRONOLOGICAL,
    MORNING_EVENTS_CHRONOLOGICAL,
    SunEventId,
)

_LOGGER = logging.getLogger(__name__)

_PREVIEW_PREFIX = f"component.{DOMAIN}.sun_event_preview."
_SUNRISE_LABEL_PREFIX = f"component.{DOMAIN}.selector.sunrise_event.options."
_SUNSET_LABEL_PREFIX = f"component.{DOMAIN}.selector.sunset_event.options."


async def async_get_event_preview_markdown(hass: HomeAssistant) -> str:
    language = hass.config.language
    preview_strings = await async_get_translations(hass, language, "sun_event_preview", [DOMAIN])
    selector_strings = await async_get_translations(hass, language, "selector", [DOMAIN])

    latitude = hass.config.latitude
    longitude = hass.config.longitude
    if latitude is None or longitude is None:
        return preview_strings[f"{_PREVIEW_PREFIX}no_location"]

    tz_name = hass.config.time_zone or "UTC"
    tz = ZoneInfo(tz_name)
    today = dt_util.now(tz).date()
    observer = Observer(latitude=latitude, longitude=longitude)

    horizon_note = ""
    visible_times: dict[SunEventId, datetime] = {}
    visible_elevations: dict[SunEventId, float] = {}
    try:
        horizon = await get_horizon_cache(hass).async_get_horizon(latitude, longitude)
    except HorizonError as err:
        _LOGGER.debug("Horizon data unavailable for preview: %s", err)
        horizon_note = preview_strings[f"{_PREVIEW_PREFIX}no_horizon_suffix"]
    else:
        try:
            visible_events = await hass.async_add_executor_job(
                visible_sun_events_from_horizon,
                latitude,
                longitude,
                today,
                tz_name,
                horizon,
            )
        except HorizonError as err:
            _LOGGER.debug("Visible sun events failed: %s", err)
            horizon_note = preview_strings[f"{_PREVIEW_PREFIX}no_horizon_suffix"]
        else:
            if visible_events.sunrise.visible_time is not None:
                visible_times[SunEventId.VISIBLE_SUNRISE] = visible_events.sunrise.visible_time
                if visible_events.sunrise.visible_solar_elevation_deg is not None:
                    visible_elevations[SunEventId.VISIBLE_SUNRISE] = visible_events.sunrise.visible_solar_elevation_deg
            if visible_events.sunset.visible_time is not None:
                visible_times[SunEventId.VISIBLE_SUNSET] = visible_events.sunset.visible_time
                if visible_events.sunset.visible_solar_elevation_deg is not None:
                    visible_elevations[SunEventId.VISIBLE_SUNSET] = visible_events.sunset.visible_solar_elevation_deg

    lines = [preview_strings[f"{_PREVIEW_PREFIX}header"]]
    chronological: tuple[SunEventId, ...] = MORNING_EVENTS_CHRONOLOGICAL + EVENING_EVENTS_CHRONOLOGICAL
    for event_id in chronological:
        line = _format_event_line(
            event_id,
            observer,
            today,
            tz,
            visible_times,
            visible_elevations,
            preview_strings,
            selector_strings,
        )
        lines.append(line)

    return "\n".join(lines) + horizon_note


def _format_event_line(
    event_id: SunEventId,
    observer: Observer,
    day: date,
    tz: ZoneInfo,
    visible_times: dict[SunEventId, datetime],
    visible_elevations: dict[SunEventId, float],
    preview_strings: dict[str, str],
    selector_strings: dict[str, str],
) -> str:
    label = _label_for(event_id, selector_strings)

    if event_id in (SunEventId.VISIBLE_SUNRISE, SunEventId.VISIBLE_SUNSET):
        moment = visible_times.get(event_id)
        if moment is None:
            return preview_strings[f"{_PREVIEW_PREFIX}not_available_no_horizon"].format(label=label)
        elevation_deg = visible_elevations.get(event_id)
        return _render_line(label, moment, tz, elevation_deg, preview_strings)

    try:
        moment = _compute_primitive(event_id, observer, day)
    except ValueError:
        return preview_strings[f"{_PREVIEW_PREFIX}not_available_polar"].format(label=label)

    elevation_deg = float(elevation(observer, moment))
    return _render_line(label, moment, tz, elevation_deg, preview_strings)


def _render_line(
    label: str,
    moment: datetime,
    tz: ZoneInfo,
    elevation_deg: float | None,
    preview_strings: dict[str, str],
) -> str:
    local_time = moment.astimezone(tz).strftime("%H:%M")
    if elevation_deg is None:
        return preview_strings[f"{_PREVIEW_PREFIX}line_without_elevation"].format(
            label=label,
            time=local_time,
        )
    return preview_strings[f"{_PREVIEW_PREFIX}line_with_elevation"].format(
        label=label,
        time=local_time,
        elevation=f"{elevation_deg:+.1f}",
    )


def _label_for(event_id: SunEventId, selector_strings: dict[str, str]) -> str:
    prefix = _SUNSET_LABEL_PREFIX if event_id in EVENING_EVENTS else _SUNRISE_LABEL_PREFIX
    return selector_strings[f"{prefix}{event_id.value}"]
