from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from custom_components.adaptive_lighting_redux.daylight_control import (
    DaylightWindow,
    apply_brightness_ramp_overrides,
)
from custom_components.adaptive_lighting_redux.sun_tracker import _circadian_brightness

UTC_TZ = ZoneInfo("UTC")
BERLIN = ZoneInfo("Europe/Berlin")


def _window_for_day(tzinfo: ZoneInfo, year: int, month: int, day: int) -> DaylightWindow:
    return DaylightWindow(
        effective_dawn=datetime(year, month, day, 5, 0, tzinfo=tzinfo),
        effective_sunrise=datetime(year, month, day, 7, 0, tzinfo=tzinfo),
        effective_sunset=datetime(year, month, day, 19, 0, tzinfo=tzinfo),
        effective_dusk=datetime(year, month, day, 21, 0, tzinfo=tzinfo),
    )


def test_translation_preserves_duration() -> None:
    window = _window_for_day(UTC_TZ, 2024, 6, 21)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=time(8, 30),
        sleep_time=time(22, 15),
        now_local=datetime(2024, 6, 21, 4, 0, tzinfo=UTC_TZ),
        tzinfo=UTC_TZ,
    )

    morning_start = overrides.morning_start
    morning_end = overrides.morning_end
    evening_start = overrides.evening_start
    evening_end = overrides.evening_end

    assert morning_start == datetime(2024, 6, 21, 6, 30, tzinfo=UTC_TZ)
    assert morning_end == datetime(2024, 6, 21, 8, 30, tzinfo=UTC_TZ)
    assert evening_start == datetime(2024, 6, 21, 20, 15, tzinfo=UTC_TZ)
    assert evening_end == datetime(2024, 6, 21, 22, 15, tzinfo=UTC_TZ)
    assert morning_start is not None
    assert morning_end is not None
    assert evening_start is not None
    assert evening_end is not None
    assert morning_end - morning_start == timedelta(hours=2)
    assert evening_end - evening_start == timedelta(hours=2)


def test_dst_nonexistent_returns_none() -> None:
    window = _window_for_day(BERLIN, 2024, 3, 31)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=time(2, 30),
        sleep_time=None,
        now_local=datetime(2024, 3, 31, 0, 30, tzinfo=BERLIN),
        tzinfo=BERLIN,
    )

    assert overrides.morning_start is None
    assert overrides.morning_end is None


def test_dst_ambiguous_uses_fold0() -> None:
    window = _window_for_day(BERLIN, 2024, 10, 27)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=time(2, 30),
        sleep_time=None,
        now_local=datetime(2024, 10, 27, 0, 30, tzinfo=BERLIN),
        tzinfo=BERLIN,
    )

    morning_start = overrides.morning_start
    morning_end = overrides.morning_end

    assert morning_start == datetime(2024, 10, 27, 0, 30, tzinfo=BERLIN)
    assert morning_end == datetime(2024, 10, 27, 2, 30, tzinfo=BERLIN, fold=0)
    assert morning_end is not None
    assert morning_end.utcoffset() == timedelta(hours=2)


def test_collapsed_ramp_returns_none() -> None:
    window = _window_for_day(UTC_TZ, 2024, 6, 21)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=time(1, 0),
        sleep_time=None,
        now_local=datetime(2024, 6, 21, 0, 0, tzinfo=UTC_TZ),
        tzinfo=UTC_TZ,
    )

    assert overrides.morning_start is None
    assert overrides.morning_end is None


def test_past_wake_time_keeps_today_morning_ramp() -> None:
    window = _window_for_day(UTC_TZ, 2024, 6, 21)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=time(7, 30),
        sleep_time=None,
        now_local=datetime(2024, 6, 21, 8, 0, tzinfo=UTC_TZ),
        tzinfo=UTC_TZ,
    )

    assert overrides.morning_start == datetime(2024, 6, 21, 5, 30, tzinfo=UTC_TZ)
    assert overrides.morning_end == datetime(2024, 6, 21, 7, 30, tzinfo=UTC_TZ)


def test_circadian_brightness_stays_max_after_wake_time() -> None:
    window = _window_for_day(UTC_TZ, 2024, 6, 21)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=time(7, 30),
        sleep_time=None,
        now_local=datetime(2024, 6, 21, 8, 0, tzinfo=UTC_TZ),
        tzinfo=UTC_TZ,
    )

    brightness = _circadian_brightness(
        datetime(2024, 6, 21, 8, 0, tzinfo=UTC_TZ),
        events=None,
        bmin=1,
        bmax=100,
        daylight_window=window,
        brightness_overrides=overrides,
    )

    assert brightness == 100


def test_past_sleep_time_keeps_today_evening_ramp() -> None:
    window = _window_for_day(UTC_TZ, 2024, 6, 21)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=None,
        sleep_time=time(22, 15),
        now_local=datetime(2024, 6, 21, 23, 0, tzinfo=UTC_TZ),
        tzinfo=UTC_TZ,
    )

    assert overrides.evening_start == datetime(2024, 6, 21, 20, 15, tzinfo=UTC_TZ)
    assert overrides.evening_end == datetime(2024, 6, 21, 22, 15, tzinfo=UTC_TZ)


def test_circadian_brightness_stays_min_after_sleep_time() -> None:
    window = _window_for_day(UTC_TZ, 2024, 6, 21)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=None,
        sleep_time=time(22, 15),
        now_local=datetime(2024, 6, 21, 23, 0, tzinfo=UTC_TZ),
        tzinfo=UTC_TZ,
    )

    brightness = _circadian_brightness(
        datetime(2024, 6, 21, 23, 0, tzinfo=UTC_TZ),
        events=None,
        bmin=1,
        bmax=100,
        daylight_window=window,
        brightness_overrides=overrides,
    )

    assert brightness == 1


def test_circadian_brightness_stays_min_after_sleep_time_across_midnight() -> None:
    window = _window_for_day(UTC_TZ, 2024, 6, 21)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=None,
        sleep_time=time(23, 0),
        now_local=datetime(2024, 6, 22, 0, 0, tzinfo=UTC_TZ),
        tzinfo=UTC_TZ,
    )

    brightness = _circadian_brightness(
        datetime(2024, 6, 22, 0, 0, tzinfo=UTC_TZ),
        events=None,
        bmin=1,
        bmax=100,
        daylight_window=window,
        brightness_overrides=overrides,
    )

    assert overrides.evening_start == datetime(2024, 6, 21, 21, 0, tzinfo=UTC_TZ)
    assert overrides.evening_end == datetime(2024, 6, 21, 23, 0, tzinfo=UTC_TZ)
    assert brightness == 1


def test_sleep_time_delays_evening_brightness_ramp_start() -> None:
    window = _window_for_day(UTC_TZ, 2024, 6, 21)
    overrides = apply_brightness_ramp_overrides(
        window=window,
        wake_time=None,
        sleep_time=time(23, 0),
        now_local=datetime(2024, 6, 21, 20, 0, tzinfo=UTC_TZ),
        tzinfo=UTC_TZ,
    )

    brightness = _circadian_brightness(
        datetime(2024, 6, 21, 20, 30, tzinfo=UTC_TZ),
        events=None,
        bmin=1,
        bmax=100,
        daylight_window=window,
        brightness_overrides=overrides,
    )

    assert overrides.evening_start == datetime(2024, 6, 21, 21, 0, tzinfo=UTC_TZ)
    assert overrides.evening_end == datetime(2024, 6, 21, 23, 0, tzinfo=UTC_TZ)
    assert brightness == 100
