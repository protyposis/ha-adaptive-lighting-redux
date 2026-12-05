"""Verify the timezone boundary used by the solar calculations."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.adaptive_lighting_redux.dt import to_local, to_utc

_BERLIN = ZoneInfo("Europe/Berlin")


def test_solar_time_conversion_preserves_dst_fold() -> None:
    instant = datetime(2026, 10, 25, 1, 30, tzinfo=UTC)
    local = to_local(instant, _BERLIN)
    assert (local.hour, local.minute, local.fold) == (2, 30, 1)
    assert to_utc(local) == instant


def test_solar_time_conversion_rejects_naive_datetimes() -> None:
    naive = datetime(2026, 10, 25, 2, 30)
    with pytest.raises(ValueError, match="to_utc requires an aware datetime"):
        to_utc(naive)
    with pytest.raises(ValueError, match="to_local requires an aware datetime"):
        to_local(naive, _BERLIN)
