from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from custom_components.adaptive_lighting_redux.clock import PlaybackClock


def test_playback_clock_crosses_midnight_and_includes_both_endpoints() -> None:
    start = datetime(2027, 6, 21, 22, tzinfo=UTC)
    end = datetime(2027, 6, 22, 2, tzinfo=UTC)
    clock = PlaybackClock(start, end, lambda: 102, started_at=100, duration=4)

    assert clock.frame(100)[0] == start
    assert clock() == datetime(2027, 6, 22, tzinfo=UTC)
    assert clock.frame(103) == (end, 104)
    assert clock.frame(105) == (end, 104)


def test_playback_clock_can_hold_time() -> None:
    start = datetime(2027, 6, 21, 10, tzinfo=UTC)
    clock = PlaybackClock(start, None, lambda: 129, started_at=100, duration=30)
    assert clock() == start
    assert clock.frame(100) == clock.frame(129) == (start, 130)


def test_playback_clock_skips_the_daylight_saving_gap() -> None:
    zone = ZoneInfo("America/Los_Angeles")
    start = datetime(2027, 3, 14, 1, tzinfo=zone)
    end = datetime(2027, 3, 14, 4, tzinfo=zone)
    clock = PlaybackClock(start, end, lambda: 102, started_at=100, duration=4)
    middle = clock()
    assert middle - start.astimezone(UTC) == timedelta(hours=1)
    assert middle.astimezone(zone).hour == 3
