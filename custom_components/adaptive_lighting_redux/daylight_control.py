"""Pure-Python daylight window synthesis. No HA imports.

Time-zone invariant: every ``datetime`` in this module's public API is
timezone-aware. Inputs (anchors from astral, ``now``) arrive in UTC.
Outputs (``DaylightWindow`` fields, ``BrightnessRampOverrides`` fields)
are UTC. The only local-time exposure is the ``wake_time`` / ``sleep_time``
``time`` objects in :func:`apply_brightness_ramp_overrides`, which are
combined with the supplied ``tzinfo`` to resolve a wall-clock instant.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .dt import to_utc

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DaylightLimitsConfig:
    daylight_min: timedelta
    daylight_max: timedelta
    morning_ramp_min: timedelta
    morning_ramp_max: timedelta
    evening_ramp_min: timedelta
    evening_ramp_max: timedelta


@dataclass(frozen=True, slots=True)
class DaylightWindow:
    effective_dawn: datetime
    effective_sunrise: datetime
    effective_sunset: datetime
    effective_dusk: datetime


@dataclass(frozen=True, slots=True)
class BrightnessRampOverrides:
    morning_start: datetime | None
    morning_end: datetime | None
    evening_start: datetime | None
    evening_end: datetime | None


def _clamp(td: timedelta, lo: timedelta, hi: timedelta) -> timedelta:
    if td < lo:
        return lo
    if td > hi:
        return hi
    return td


def _resolve_local_target(
    target_date: date,
    target_time: time,
    tzinfo: ZoneInfo,
    ramp_name: str,
) -> datetime | None:
    """Resolve a local wall-clock ``(date, time)`` to a UTC instant.

    Handles DST edge cases:

    - Spring-forward gap (non-existent local time): returns ``None`` and
      logs a warning. Detected via the stdlib idiom that an aware datetime
      in a gap does not survive a UTC round-trip unchanged.
    - Fall-back overlap (ambiguous local time): picks ``fold=0``, the
      pre-transition instant (still daylight saving), matching the
      convention used elsewhere in the integration.
    """
    dt_local = datetime.combine(target_date, target_time, tzinfo=tzinfo)

    if dt_local != dt_local.astimezone(UTC).astimezone(tzinfo):
        _LOGGER.warning(
            "Ignoring %s brightness ramp override for nonexistent local time %s in %s",
            ramp_name,
            dt_local.strftime("%Y-%m-%d %H:%M"),
            tzinfo,
        )
        return None

    return to_utc(dt_local.replace(fold=0))


def _translate_ramp(
    anchor_start: datetime,
    anchor_end: datetime,
    target_end: datetime,
) -> tuple[datetime, datetime]:
    """Shift an anchor ramp so its end lands on *target_end*, preserving width.

    Width is preserved in *wall-clock* terms in the anchor's local tz, not in
    absolute UTC instants. This matches user expectations for sleep/wake
    schedules: if wake_time=07:00 and the ramp is 2h long, the user wants the
    ramp to start at 05:00 wall-clock regardless of DST transitions in
    between. Across a DST boundary, the wall-clock width may differ from the
    real-time width by one hour.

    Implementation: ``target_end`` is converted into ``anchor_end``'s tzinfo
    before subtraction, so ``ZoneInfo``'s wall-clock-style ``__sub__`` (which
    operates on naive fields and ignores per-instant utcoffset differences)
    yields the desired wall-clock shift.

    Returns ``(shifted_start, shifted_end)`` in the same tz as the anchors.
    """
    anchor_tz = anchor_end.tzinfo
    assert anchor_tz is not None, "anchor_end must be tz-aware"
    target_end_anchor_tz = target_end.astimezone(anchor_tz)
    shift = target_end_anchor_tz - anchor_end
    return anchor_start + shift, anchor_end + shift


def _invalid_shifted_ramp(
    ramp_name: str,
    shifted_start: datetime,
    shifted_end: datetime,
) -> bool:
    if shifted_end > shifted_start:
        return False

    _LOGGER.warning(
        "Ignoring %s brightness ramp override because shifted end %s is not after start %s",
        ramp_name,
        shifted_end.isoformat(),
        shifted_start.isoformat(),
    )
    return True


def _morning_underflows_midnight(
    shifted_start: datetime,
    today_local: date,
    tzinfo: ZoneInfo,
) -> bool:
    midnight = datetime.combine(today_local, time.min, tzinfo=tzinfo)
    if shifted_start >= midnight:
        return False

    _LOGGER.warning(
        "Ignoring morning brightness ramp override because shifted start %s is before %s",
        shifted_start.isoformat(),
        midnight.isoformat(),
    )
    return True


def _apply_ramp_override(
    *,
    ramp_name: str,
    anchor_start: datetime,
    anchor_end: datetime,
    target_time: time | None,
    today_local: date,
    now_local: datetime,
    tzinfo: ZoneInfo,
    reject_morning_underflow: bool,
    roll_past_end_to_tomorrow: bool,
) -> tuple[datetime | None, datetime | None]:
    if target_time is None:
        return None, None

    target_end = _resolve_local_target(today_local, target_time, tzinfo, ramp_name)
    if target_end is None:
        return None, None

    shifted_start, shifted_end = _translate_ramp(anchor_start, anchor_end, target_end)
    if roll_past_end_to_tomorrow and shifted_end <= now_local:
        tomorrow_local = today_local + timedelta(days=1)
        target_end = _resolve_local_target(
            tomorrow_local,
            target_time,
            tzinfo,
            ramp_name,
        )
        if target_end is None:
            return None, None
        shifted_start, shifted_end = _translate_ramp(anchor_start, anchor_end, target_end)

    if _invalid_shifted_ramp(ramp_name, shifted_start, shifted_end):
        return None, None

    if reject_morning_underflow and _morning_underflows_midnight(
        shifted_start,
        today_local,
        tzinfo,
    ):
        return None, None

    return shifted_start, shifted_end


def apply_brightness_ramp_overrides(
    window: DaylightWindow,
    wake_time: time | None,
    sleep_time: time | None,
    now_local: datetime,
    tzinfo: ZoneInfo,
) -> BrightnessRampOverrides:
    today_local = now_local.date()
    morning_start, morning_end = _apply_ramp_override(
        ramp_name="morning",
        anchor_start=window.effective_dawn,
        anchor_end=window.effective_sunrise,
        target_time=wake_time,
        today_local=today_local,
        now_local=now_local,
        tzinfo=tzinfo,
        reject_morning_underflow=True,
        roll_past_end_to_tomorrow=True,
    )
    evening_start, evening_end = _apply_ramp_override(
        ramp_name="evening",
        anchor_start=window.effective_sunset,
        anchor_end=window.effective_dusk,
        target_time=sleep_time,
        today_local=today_local,
        now_local=now_local,
        tzinfo=tzinfo,
        reject_morning_underflow=False,
        roll_past_end_to_tomorrow=False,
    )

    return BrightnessRampOverrides(
        morning_start=morning_start,
        morning_end=morning_end,
        evening_start=evening_start,
        evening_end=evening_end,
    )


def synthesize_daylight_window(
    raw_sunrise: datetime | None,
    raw_sunset: datetime | None,
    raw_dawn: datetime | None,
    raw_dusk: datetime | None,
    solar_noon: datetime,
    noon_elevation_deg: float,
    limits: DaylightLimitsConfig,
) -> DaylightWindow:
    if raw_sunrise is not None and raw_sunset is not None and raw_sunrise > raw_sunset:
        raise ValueError(f"raw_sunrise ({raw_sunrise}) is after raw_sunset ({raw_sunset})")

    both_present = raw_sunrise is not None and raw_sunset is not None
    neither_present = raw_sunrise is None and raw_sunset is None

    if both_present:
        assert raw_sunrise is not None and raw_sunset is not None
        raw_duration = raw_sunset - raw_sunrise
        daylight = _clamp(raw_duration, limits.daylight_min, limits.daylight_max)
    elif neither_present:
        if noon_elevation_deg > 0:
            daylight = _clamp(timedelta(hours=24), limits.daylight_min, limits.daylight_max)
        else:
            daylight = _clamp(timedelta(0), limits.daylight_min, limits.daylight_max)
    else:
        daylight = _clamp(timedelta(hours=24), limits.daylight_min, limits.daylight_max)

    half = daylight / 2
    effective_sunrise = solar_noon - half
    effective_sunset = solar_noon + half

    if raw_dawn is not None and raw_sunrise is not None:
        morning_ramp = _clamp(
            raw_sunrise - raw_dawn,
            limits.morning_ramp_min,
            limits.morning_ramp_max,
        )
    else:
        morning_ramp = limits.morning_ramp_max

    if raw_dusk is not None and raw_sunset is not None:
        evening_ramp = _clamp(
            raw_dusk - raw_sunset,
            limits.evening_ramp_min,
            limits.evening_ramp_max,
        )
    else:
        evening_ramp = limits.evening_ramp_max

    effective_dawn = effective_sunrise - morning_ramp
    effective_dusk = effective_sunset + evening_ramp

    return DaylightWindow(
        effective_dawn=effective_dawn,
        effective_sunrise=effective_sunrise,
        effective_sunset=effective_sunset,
        effective_dusk=effective_dusk,
    )
