from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import midnight, noon
from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_SLEEP_TIME, CONF_WAKE_TIME, ENTRY_TYPE_SIMULATED
from .daylight_control import DaylightWindow
from .event_resolver import _compute_primitive
from .hass_utils import get_solar_observer
from .horizon import (
    HorizonError,
    HorizonProfile,
    VisibleSunEvent,
    VisibleSunEvents,
    visible_sun_events_from_horizon,
)
from .horizon_cache import get_horizon_cache
from .sun_events import (
    EVENING_EVENTS_CHRONOLOGICAL,
    MORNING_EVENTS_CHRONOLOGICAL,
    SunEventId,
)
from .sun_tracker import SolarEvents

if TYPE_CHECKING:
    from . import AdaptiveLightingConfigEntry

_LOCATION_KEYS = {CONF_LATITUDE, CONF_LONGITUDE}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: AdaptiveLightingConfigEntry,
) -> dict[str, object]:
    if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
        return {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "entry_type": ENTRY_TYPE_SIMULATED,
            "simulated_devices": async_redact_data(list(entry.data.get("simulated_devices", [])), _LOCATION_KEYS),
        }
    controller = entry.runtime_data if hasattr(entry, "runtime_data") else None
    subentries = {
        subentry_id: {
            "subentry_type": subentry.subentry_type,
            "title": subentry.title,
            "data": dict(subentry.data),
        }
        for subentry_id, subentry in entry.subentries.items()
    }
    base: dict[str, object] = async_redact_data(
        {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "data": dict(entry.data),
            "options": dict(entry.options),
            "subentries": subentries,
        },
        _LOCATION_KEYS,
    )
    if controller is None:
        base["error"] = "controller_not_initialized"
        return base
    base["now"] = dt_util.utcnow().isoformat()
    try:
        base["sun_elevation_deg"] = await controller.async_get_current_sun_elevation_deg()
    except Exception as exc:
        base["sun_elevation_deg_error"] = type(exc).__name__
    base["solar_events"] = _serialize_solar_events(controller._solar_events)
    base["daylight_window_real"] = _serialize_daylight_window(getattr(controller, "_daylight_window_real", None))
    base["daylight_window_user"] = _serialize_daylight_window(getattr(controller, "_daylight_window_user", None))
    base["today_sun_events"], base["horizon_profile"] = await _build_today_sun_events(hass)
    lights: dict[str, object] = {}
    for entity_id in controller.managed_entity_ids:
        light = controller.get_light(entity_id)
        if light is None:
            lights[entity_id] = {"managed": False}
            continue
        caps = light.capabilities
        try:
            adaptive_values = await controller.async_get_current_adaptive_values(entity_id)
        except Exception:
            adaptive_values = None
        lights[entity_id] = {
            "is_on": light.is_on,
            "sleep_mode": light.sleep_mode,
            "workaround": light.workaround.value,
            "workaround_resolved": controller.light_controller.get_workaround_type(entity_id).value,
            "adaptive_brightness_pct": adaptive_values.brightness_pct if adaptive_values else None,
            "adaptive_color_temp_kelvin": adaptive_values.color_temp_kelvin if adaptive_values else None,
            "manual": {
                "brightness_manual": light.manual.brightness_manual,
                "color_manual": light.manual.color_manual,
            },
            "capabilities": None
            if caps is None
            else {
                "supports_brightness": caps.supports_brightness,
                "supports_color_temp": caps.supports_color_temp,
                "is_onoff_only": caps.is_onoff_only,
            },
        }
    base["lights"] = lights
    _add_schedule_time_diag(
        base, "next_wake_time", controller._schedule_override.wake_time, entry.options.get(CONF_WAKE_TIME)
    )
    _add_schedule_time_diag(
        base, "next_sleep_time", controller._schedule_override.sleep_time, entry.options.get(CONF_SLEEP_TIME)
    )
    return base


def _add_schedule_time_diag(
    base: dict[str, object],
    key: str,
    service_override: time | None,
    settings_value: str | None,
) -> None:
    if service_override is not None:
        base[key] = f"{service_override.isoformat()} (service/once)"
    elif settings_value is not None:
        t = time.fromisoformat(settings_value)
        base[key] = f"{t.isoformat()} (settings)"


def _serialize_datetime(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _serialize_solar_events(solar_events: SolarEvents | None) -> dict[str, str | None] | None:
    if solar_events is None:
        return None
    return {
        "dawn": _serialize_datetime(solar_events.dawn),
        "noon": _serialize_datetime(solar_events.noon),
        "dusk": _serialize_datetime(solar_events.dusk),
        "sunrise": _serialize_datetime(solar_events.sunrise),
        "sunset": _serialize_datetime(solar_events.sunset),
        "raw_sunrise": _serialize_datetime(solar_events.raw_sunrise),
        "raw_sunset": _serialize_datetime(solar_events.raw_sunset),
        "visible_sunrise": _serialize_datetime(solar_events.visible_sunrise),
        "visible_sunset": _serialize_datetime(solar_events.visible_sunset),
        "morning_ramp_start": _serialize_datetime(solar_events.morning_ramp_start),
        "morning_ramp_end": _serialize_datetime(solar_events.morning_ramp_end),
        "evening_ramp_start": _serialize_datetime(solar_events.evening_ramp_start),
        "evening_ramp_end": _serialize_datetime(solar_events.evening_ramp_end),
    }


def _serialize_daylight_window(window: DaylightWindow | None) -> dict[str, str] | None:
    if window is None:
        return None
    return {
        "effective_dawn": window.effective_dawn.isoformat(),
        "effective_sunrise": window.effective_sunrise.isoformat(),
        "effective_sunset": window.effective_sunset.isoformat(),
        "effective_dusk": window.effective_dusk.isoformat(),
    }


async def _build_today_sun_events(
    hass: HomeAssistant,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Build today's full sun-event list plus the local horizon profile.

    Mirrors the data the runtime uses to anchor adaptation. Each event row
    carries UTC + local time, and visible sunrise/sunset additionally carry the
    interpolated terrain horizon height. The horizon block surfaces the raw
    PVGIS azimuth/height samples so the cache state is fully inspectable.
    """

    try:
        observer = get_solar_observer(hass)
    except Exception:
        return [], {"available": False, "error": "location_unavailable"}

    latitude = float(observer.latitude)
    longitude = float(observer.longitude)
    tz_name = str(hass.config.time_zone)
    tz = ZoneInfo(tz_name)
    today = dt_util.now(tz).date()
    horizon_block: dict[str, object] = {}
    horizon: HorizonProfile | None = None
    try:
        horizon = await get_horizon_cache(hass).async_get_horizon(latitude, longitude, cache_only=True)
    except HorizonError as exc:
        horizon_block["available"] = False
        # PVGIS error messages can include the request URL and its coordinates.
        horizon_block["error"] = type(exc).__name__
    else:
        horizon_block["available"] = True
        horizon_block["point_count"] = len(horizon.azimuths_deg)
        horizon_block["azimuths_deg"] = list(horizon.azimuths_deg)
        horizon_block["heights_deg"] = list(horizon.heights_deg)

    visible: VisibleSunEvents | None = None
    if horizon is not None:
        try:
            visible = await hass.async_add_executor_job(
                visible_sun_events_from_horizon,
                latitude,
                longitude,
                today,
                tz_name,
                horizon,
            )
        except HorizonError as exc:
            horizon_block["visible_events_error"] = str(exc)

    rows: list[dict[str, object]] = []
    for event_id in MORNING_EVENTS_CHRONOLOGICAL:
        rows.append(_event_row(event_id, observer, today, tz, visible))
    rows.append(_synthetic_row("solar_noon", noon(observer, today, tzinfo=UTC), tz))
    for event_id in EVENING_EVENTS_CHRONOLOGICAL:
        rows.append(_event_row(event_id, observer, today, tz, visible))
    rows.append(
        _synthetic_row(
            "solar_midnight",
            midnight(observer, today + timedelta(days=1), tzinfo=UTC),
            tz,
        )
    )
    rows.sort(key=_sort_key)
    return rows, horizon_block


def _event_row(
    event_id: SunEventId,
    observer: Observer,
    day: date,
    tz: ZoneInfo,
    visible: VisibleSunEvents | None,
) -> dict[str, object]:
    row: dict[str, object] = {"event": event_id.value}
    if event_id is SunEventId.VISIBLE_SUNRISE:
        return row | _visible_event_fields(visible.sunrise if visible else None, tz)
    if event_id is SunEventId.VISIBLE_SUNSET:
        return row | _visible_event_fields(visible.sunset if visible else None, tz)
    try:
        moment = _compute_primitive(event_id, observer, day)
    except ValueError as exc:
        row["available"] = False
        row["reason"] = str(exc)
        return row
    return row | _time_fields(moment, tz)


def _visible_event_fields(event: VisibleSunEvent | None, tz: ZoneInfo) -> dict[str, object]:
    if event is None or event.visible_time is None:
        return {"available": False, "reason": "horizon_data_unavailable_or_no_intersection"}
    # event.ideal_time is built via astral with the local tz (see horizon.py),
    # so it needs an explicit .astimezone(UTC) before being labelled as UTC.
    ideal = event.ideal_time
    return _time_fields(event.visible_time, tz) | {
        "horizon_height_deg": event.horizon_height_deg,
        "visible_solar_elevation_deg": event.visible_solar_elevation_deg,
        "visible_azimuth_deg": event.visible_azimuth_deg,
        "ideal_time_utc": ideal.astimezone(UTC).isoformat() if ideal else None,
        "ideal_time_local": ideal.astimezone(tz).isoformat() if ideal else None,
        "ideal_horizon_height_deg": event.ideal_horizon_height_deg,
        "precision_seconds": event.precision_seconds,
    }


def _synthetic_row(name: str, moment: datetime, tz: ZoneInfo) -> dict[str, object]:
    return {"event": name} | _time_fields(moment, tz)


def _time_fields(moment: datetime, tz: ZoneInfo) -> dict[str, object]:
    return {
        "available": True,
        "time_utc": moment.astimezone(UTC).isoformat(),
        "time_local": moment.astimezone(tz).isoformat(),
    }


def _sort_key(row: dict[str, object]) -> tuple[int, str]:
    # Unavailable rows sort to the end while preserving their declared order
    # within their group via the event name.
    return (0, str(row["time_utc"])) if row.get("available") else (1, str(row.get("event", "")))
