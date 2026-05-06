"""Pure resolver from a SunEventId + day + observer to a UTC datetime anchor.

No Home Assistant imports. Imported by the controller to compute brightness
anchors per tick and by tests for behavioural verification.

Resolution order is: compute event -> apply offset -> apply earliest clamp ->
apply latest clamp. Clamping never sets ``used_fallback``; only walking past
the primary entry of the per-event fallback chain (or hitting the ultimate
``fallback_default``, or a visible-event provider miss) does.

When both ``earliest`` and ``latest`` are set, the caller MUST guarantee
``earliest < latest``. The resolver does not silently swap or repair an
inverted window — that is a config-flow validation responsibility.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta, tzinfo

from astral import Observer
from astral.sun import SunDirection, blue_hour, dawn, dusk, golden_hour, sunrise, sunset

from .sun_events import EVENING_FALLBACK_CHAIN, MORNING_EVENTS, MORNING_FALLBACK_CHAIN, SunEventId

VisibleEventProvider = Callable[[SunEventId, date], datetime | None]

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
    earliest: time | None,
    latest: time | None,
    fallback_default: time,
    visible_event_provider: VisibleEventProvider | None,
    tz: tzinfo,
) -> tuple[datetime, bool]:
    """Resolve *event_id* on *day* to a UTC datetime, with offset and clamps.

    Returns ``(resolved_utc, used_fallback)``. ``used_fallback`` is True when
    the primary event was unavailable (polar day/night) or the visible-event
    provider returned no value, forcing a chain walk or default-time fallback.
    """
    _validate_window(earliest, latest)

    base, used_fallback = _compute_event(event_id, observer, day, fallback_default, visible_event_provider, tz)
    shifted = base + timedelta(minutes=offset_minutes)
    final = _apply_window(shifted, earliest, latest, day, tz)
    return final, used_fallback


def _validate_window(earliest: time | None, latest: time | None) -> None:
    if earliest is not None and latest is not None and earliest >= latest:
        msg = f"earliest must be strictly less than latest, got earliest={earliest}, latest={latest}"
        raise ValueError(msg)


def _compute_event(
    event_id: SunEventId,
    observer: Observer,
    day: date,
    fallback_default: time,
    visible_event_provider: VisibleEventProvider | None,
    tz: tzinfo,
) -> tuple[datetime, bool]:
    if event_id in (SunEventId.VISIBLE_SUNRISE, SunEventId.VISIBLE_SUNSET):
        return _compute_visible(event_id, observer, day, fallback_default, visible_event_provider, tz)

    chain = _chain_for(event_id)
    for index, candidate in enumerate(chain):
        try:
            value = _compute_primitive(candidate, observer, day)
        except ValueError:
            continue
        return value, index > 0
    return _local_to_utc(day, fallback_default, tz), True


def _compute_visible(
    event_id: SunEventId,
    observer: Observer,
    day: date,
    fallback_default: time,
    visible_event_provider: VisibleEventProvider | None,
    tz: tzinfo,
) -> tuple[datetime, bool]:
    if visible_event_provider is not None:
        provided = visible_event_provider(event_id, day)
        if provided is not None:
            return provided, False
    plain = SunEventId.SUNRISE if event_id is SunEventId.VISIBLE_SUNRISE else SunEventId.SUNSET
    chain = _chain_for(plain)
    for candidate in chain:
        try:
            value = _compute_primitive(candidate, observer, day)
        except ValueError:
            continue
        return value, True
    return _local_to_utc(day, fallback_default, tz), True


def _chain_for(event_id: SunEventId) -> tuple[SunEventId, ...]:
    if event_id in MORNING_EVENTS:
        return MORNING_FALLBACK_CHAIN[event_id]
    return EVENING_FALLBACK_CHAIN[event_id]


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


def _apply_window(
    value: datetime,
    earliest: time | None,
    latest: time | None,
    day: date,
    tz: tzinfo,
) -> datetime:
    if earliest is not None:
        floor = _local_to_utc(day, earliest, tz)
        if value < floor:
            value = floor
    if latest is not None:
        ceiling = _local_to_utc(day, latest, tz)
        if value > ceiling:
            value = ceiling
    return value


def _local_to_utc(day: date, local_time: time, tz: tzinfo) -> datetime:
    return datetime.combine(day, local_time, tzinfo=tz).astimezone(UTC)
