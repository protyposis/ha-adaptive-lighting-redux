from datetime import time

import pytest

from custom_components.adaptive_lighting_redux.preview import Preview


@pytest.mark.parametrize(
    ("start", "end", "middle"),
    [(time(0), time(0), time(12)), (time(22), time(2), time(0)), (time(6), time(10), time(8))],
)
def test_preview_playback_includes_both_endpoints(start: time, end: time, middle: time) -> None:
    preview = Preview(start, end, started_at=100, duration=4)
    assert preview.frame(100)[0] == start
    assert preview.frame(102)[0] == middle
    assert preview.frame(103) == (end, 104)
    assert preview.frame(105) == (end, 104)


def test_preview_hold_keeps_time_until_deadline() -> None:
    preview = Preview(time(10), None, started_at=100, duration=30)
    assert preview.frame(100) == preview.frame(129) == (time(10), 130)
