from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.adaptive_lighting_redux.preview import Preview


@pytest.mark.parametrize(
    ("start", "end", "middle"),
    [
        (datetime(2027, 6, 21, tzinfo=UTC), datetime(2027, 6, 22, tzinfo=UTC), datetime(2027, 6, 21, 12, tzinfo=UTC)),
        (
            datetime(2027, 6, 21, 22, tzinfo=UTC),
            datetime(2027, 6, 22, 2, tzinfo=UTC),
            datetime(2027, 6, 22, tzinfo=UTC),
        ),
    ],
)
def test_preview_playback_includes_both_endpoints(start: datetime, end: datetime, middle: datetime) -> None:
    preview = Preview(start, end, started_at=100, duration=4)
    assert preview.frame(100)[0] == start
    assert preview.frame(102)[0] == middle
    assert preview.frame(103) == (end, 104)
    assert preview.frame(105) == (end, 104)


def test_preview_hold_keeps_time_until_deadline() -> None:
    start = datetime(2027, 6, 21, 10, tzinfo=UTC)
    preview = Preview(start, None, started_at=100, duration=30)
    assert preview.frame(100) == preview.frame(129) == (start, 130)


def test_preview_playback_skips_the_daylight_saving_gap() -> None:
    zone = ZoneInfo("America/Los_Angeles")
    start = datetime(2027, 3, 14, 1, tzinfo=zone)
    end = datetime(2027, 3, 14, 4, tzinfo=zone)
    preview = Preview(start, end, started_at=100, duration=4)
    middle, _ = preview.frame(102)
    assert middle - start.astimezone(UTC) == timedelta(hours=1)
    assert middle.astimezone(zone).hour == 3
