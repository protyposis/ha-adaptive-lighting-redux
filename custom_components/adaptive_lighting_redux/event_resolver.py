"""Pure resolver from a SunEventId + day + observer to a UTC datetime anchor.

No Home Assistant imports. Imported by the controller to compute brightness
anchors per tick and by tests for behavioural verification.

Resolution order is: compute event -> apply offset.

Returns ``None`` when the event cannot be computed for the given observer and
day (e.g. polar day/night).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from astral import Observer, SunDirection
from astral.sun import blue_hour, dawn, dusk, golden_hour, sunrise, sunset

from .sun_events import MORNING_EVENTS, SunEventId

_DEPRESSION_BY_EVENT: dict[SunEventId, int] = {
    SunEventId.CIVIL_DAWN: 6,
    SunEventId.CIVIL_DUSK: 6,
    SunEventId.NAUTICAL_DAWN: 12,
    SunEventId.NAUTICAL_DUSK: 12,
    SunEventId.ASTRONOMICAL_DAWN: 18,
    SunEventId.ASTRONOMICAL_DUSK: 18,
}


def resolve_anchor(
    event_id: SunEventId,
    observer: Observer,
    day: date,
    *,
    offset_minutes: int,
    visible_sunrise: datetime | None,
    visible_sunset: datetime | None,
) -> datetime | None:
    """Resolve *event_id* on *day* to a UTC datetime, with offset applied.

    Returns ``None`` when the event cannot be computed (e.g. polar day/night).
    """
    base = _compute_event(event_id, observer, day, visible_sunrise, visible_sunset)
    if base is None:
        return None
    return base + timedelta(minutes=offset_minutes)


def _compute_event(
    event_id: SunEventId,
    observer: Observer,
    day: date,
    visible_sunrise: datetime | None,
    visible_sunset: datetime | None,
) -> datetime | None:
    if event_id is SunEventId.VISIBLE_SUNRISE:
        if visible_sunrise is not None:
            return visible_sunrise
        try:
            return sunrise(observer, day, tzinfo=UTC)
        except ValueError:
            return None

    if event_id is SunEventId.VISIBLE_SUNSET:
        if visible_sunset is not None:
            return visible_sunset
        try:
            return sunset(observer, day, tzinfo=UTC)
        except ValueError:
            return None

    try:
        return _compute_primitive(event_id, observer, day)
    except ValueError:
        return None


def _compute_primitive(event_id: SunEventId, observer: Observer, day: date) -> datetime:
    if event_id is SunEventId.SUNRISE:
        return sunrise(observer, day, tzinfo=UTC)
    if event_id is SunEventId.SUNSET:
        return sunset(observer, day, tzinfo=UTC)
    if event_id in _DEPRESSION_BY_EVENT:
        depression = _DEPRESSION_BY_EVENT[event_id]
        if event_id in MORNING_EVENTS:
            return dawn(observer, day, depression=depression, tzinfo=UTC)
        return dusk(observer, day, depression=depression, tzinfo=UTC)
    if event_id is SunEventId.BLUE_HOUR_START_MORNING:
        return blue_hour(observer, day, direction=SunDirection.RISING, tzinfo=UTC)[0]
    if event_id is SunEventId.BLUE_HOUR_END_MORNING:
        return blue_hour(observer, day, direction=SunDirection.RISING, tzinfo=UTC)[1]
    if event_id is SunEventId.BLUE_HOUR_START_EVENING:
        return blue_hour(observer, day, direction=SunDirection.SETTING, tzinfo=UTC)[0]
    if event_id is SunEventId.BLUE_HOUR_END_EVENING:
        return blue_hour(observer, day, direction=SunDirection.SETTING, tzinfo=UTC)[1]
    if event_id is SunEventId.GOLDEN_HOUR_START_MORNING:
        return golden_hour(observer, day, direction=SunDirection.RISING, tzinfo=UTC)[0]
    if event_id is SunEventId.GOLDEN_HOUR_END_MORNING:
        return golden_hour(observer, day, direction=SunDirection.RISING, tzinfo=UTC)[1]
    if event_id is SunEventId.GOLDEN_HOUR_START_EVENING:
        return golden_hour(observer, day, direction=SunDirection.SETTING, tzinfo=UTC)[0]
    if event_id is SunEventId.GOLDEN_HOUR_END_EVENING:
        return golden_hour(observer, day, direction=SunDirection.SETTING, tzinfo=UTC)[1]
    msg = f"Unsupported sun event for primitive computation: {event_id}"
    raise ValueError(msg)
