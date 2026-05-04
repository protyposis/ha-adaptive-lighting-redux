"""Unit tests for PVGIS horizon and visible sun-event helpers."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Self
from urllib.error import HTTPError, URLError

import pytest

from custom_components.adaptive_lighting_redux.horizon import (
    HorizonDataError,
    HorizonProfile,
    HorizonRequestError,
    _interpolate,
    _interpolate_crossing_time,
    _pvgis_azimuth_to_compass_deg,
    _unique_sorted_pairs,
    deserialize_horizon_profile,
    fetch_pvgis_horizon,
    interpolate_horizon_height,
    serialize_horizon_profile,
    visible_sun_events,
    visible_sun_events_from_horizon,
)


def _h(s: str) -> tuple[float, ...]:
    return tuple(float(v) for v in s.split())


HORIZON_HEIGHTS: dict[str, tuple[float, ...]] = {
    "vienna": _h(
        "2.3 2.3 2.3 2.3 2.3 1.1 1.1 1.1 1.1 0.8 1.5 1.5"
        " 1.5 1.5 1.5 0.8 0.8 0.8 0.8 0.8 1.1 1.1 1.1 1.5"
        " 1.5 1.5 4.6 4.6 4.6 4.6 4.6 4.6 4.6 3.8 3.8 3.8"
        " 3.8 3.8 3.8 3.8 3.8 3.8 3.8 3.8 2.3 2.3 2.3 2.3"
    ),
    "zurich": _h(
        "1.9 2.7 3.1 3.8 5.7 6.9 7.6 7.3 6.9 6.5 5.3 5.3"
        " 5.0 4.6 3.8 3.4 2.7 1.9 2.3 1.9 1.9 1.9 1.9 1.9"
        " 1.9 1.9 2.7 3.1 3.4 4.2 4.2 5.3 4.6 3.8 2.7 2.3"
        " 2.3 1.5 1.1 0.8 0.8 1.5 1.5 2.3 2.7 2.7 1.9 1.5"
    ),
    "north_cape": _h(
        "0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0"
        " 0.0 0.0 0.0 0.0 0.4 0.4 0.4 0.4 0.4 0.0 0.0 0.0"
        " 0.0 0.0 0.0 0.0 0.0 0.0 0.4 0.0 0.0 0.0 0.0 0.0"
        " 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0"
    ),
    "quito": _h(
        "0.8 0.4 0.8 0.8 1.5 2.3 2.3 3.1 3.8 3.4 3.4 3.1"
        " 3.4 4.2 4.6 4.6 4.2 4.2 4.2 4.2 2.7 2.3 2.7 1.9"
        " 1.5 1.5 0.4 0.8 1.9 2.3 2.3 1.9 2.7 3.8 4.6 6.9"
        " 7.6 8.0 8.0 7.3 5.7 4.2 2.7 1.5 1.1 1.5 1.9 1.9"
    ),
    "south_pole": (0.0,) * 48,
    "phantom_ranch": _h(
        "18.0 16.4 15.7 11.1  6.5  8.8 30.9 30.9 30.9 30.9 30.9 30.9"
        " 30.9 30.9 30.9 34.4 35.1 35.1 35.1 35.1 35.1 35.1 27.1 16.4"
        " 16.4 16.4 16.4 16.4 16.4 16.4 13.0 12.2 15.7 15.7 18.7 18.7"
        " 19.9 22.5 23.3 26.0 28.3 28.6 26.7 25.2 22.2 21.4 21.4 21.0"
    ),
}


def test_pvgis_azimuth_converts_to_compass_degrees() -> None:
    assert _pvgis_azimuth_to_compass_deg(0) == 180
    assert _pvgis_azimuth_to_compass_deg(-90) == 90
    assert _pvgis_azimuth_to_compass_deg(90) == 270


def test_interpolate_horizon_height_between_points() -> None:
    horizon = HorizonProfile(
        azimuths_deg=(0.0, 90.0, 180.0, 270.0),
        heights_deg=(0.0, 9.0, 18.0, 27.0),
    )

    assert interpolate_horizon_height(45.0, horizon) == pytest.approx(4.5)


def test_interpolate_horizon_height_wraps_around_north() -> None:
    horizon = HorizonProfile(
        azimuths_deg=(10.0, 180.0, 350.0),
        heights_deg=(10.0, 20.0, 30.0),
    )

    assert interpolate_horizon_height(0.0, horizon) == pytest.approx(20.0)


def test_visible_sun_events_flat_horizon_matches_ideal_events() -> None:
    horizon = HorizonProfile(
        azimuths_deg=tuple(float(deg) for deg in range(0, 360, 45)),
        heights_deg=(0.0,) * 8,
    )

    events = visible_sun_events_from_horizon(
        latitude=46.6167,
        longitude=14.3,
        day=date(2026, 6, 21),
        timezone_name="UTC",
        horizon=horizon,
        step_seconds=120,
    )

    assert events.sunrise.visible_time is not None
    assert events.sunset.visible_time is not None
    assert events.sunrise.ideal_time is not None
    assert events.sunset.ideal_time is not None
    assert _seconds_between(events.sunrise.visible_time, events.sunrise.ideal_time) < 180
    assert _seconds_between(events.sunset.visible_time, events.sunset.ideal_time) < 180
    assert events.sunrise.visible_azimuth_deg is not None
    assert events.sunset.visible_azimuth_deg is not None


@pytest.mark.parametrize(
    (
        "horizon_name",
        "latitude",
        "longitude",
        "timezone_name",
        "day",
        "expected_sunrise",
        "expected_sunset",
    ),
    [
        (
            "vienna",
            48.2082,
            16.3738,
            "Europe/Vienna",
            date(2026, 3, 20),
            "2026-03-20T06:09:37.792271+01:00",
            "2026-03-20T17:40:26.563497+01:00",
        ),
        (
            "zurich",
            47.3769,
            8.5417,
            "Europe/Zurich",
            date(2026, 6, 21),
            "2026-06-21T06:21:26.141064+02:00",
            "2026-06-21T21:13:48.996155+02:00",
        ),
        (
            "north_cape",
            71.1695,
            25.7830,
            "Europe/Oslo",
            date(2026, 6, 21),
            None,
            None,
        ),
        (
            "north_cape",
            71.1695,
            25.7830,
            "Europe/Oslo",
            date(2026, 12, 21),
            None,
            None,
        ),
        (
            "quito",
            -0.1807,
            -78.4678,
            "America/Guayaquil",
            date(2026, 3, 20),
            "2026-03-20T06:34:02.728485-05:00",
            "2026-03-20T17:51:11.921307-05:00",
        ),
        (
            "south_pole",
            -90.0,
            0.0,
            "Antarctica/South_Pole",
            date(2026, 6, 21),
            None,
            None,
        ),
        (
            "phantom_ranch",
            36.105,
            -112.095,
            "America/Phoenix",
            date(2026, 6, 21),
            "2026-06-21T07:58:36.003141-07:00",
            "2026-06-21T17:41:09.820977-07:00",
        ),
    ],
)
def test_visible_sun_events_with_mocked_pvgis_response(
    monkeypatch: pytest.MonkeyPatch,
    horizon_name: str,
    latitude: float,
    longitude: float,
    timezone_name: str,
    day: date,
    expected_sunrise: str | None,
    expected_sunset: str | None,
) -> None:
    monkeypatch.setattr(
        "custom_components.adaptive_lighting_redux.horizon.urlopen",
        lambda *args, **kwargs: MockResponse(_pvgis_response(HORIZON_HEIGHTS[horizon_name])),
    )

    events, horizon = visible_sun_events(
        latitude=latitude,
        longitude=longitude,
        day=day,
        timezone_name=timezone_name,
        step_seconds=30,
    )

    assert len(horizon.heights_deg) == 48
    _assert_optional_datetime(events.sunrise.visible_time, expected_sunrise)
    _assert_optional_datetime(events.sunset.visible_time, expected_sunset)


def _seconds_between(left: datetime, right: datetime) -> float:
    return abs((left.astimezone(UTC) - right.astimezone(UTC)).total_seconds())


def _assert_optional_datetime(actual: datetime | None, expected: str | None) -> None:
    if expected is None:
        assert actual is None
        return
    assert actual is not None
    assert _seconds_between(actual, datetime.fromisoformat(expected)) < 1


def _pvgis_response(heights: tuple[float, ...]) -> bytes:
    rows = ["A\t\tH_hor"]
    for index, height in enumerate(heights):
        compass_azimuth = index * 7.5
        pvgis_azimuth = compass_azimuth - 180.0
        rows.append(f"{pvgis_azimuth:.1f}\t\t{height:.1f}")
    return "\n".join(rows).encode()


class MockResponse:
    status = 200

    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


def test_serialize_roundtrip() -> None:
    profile = HorizonProfile(
        azimuths_deg=(0.0, 90.0, 180.0, 270.0),
        heights_deg=(1.5, 3.0, 2.25, 0.75),
    )
    text = serialize_horizon_profile(profile)
    restored = deserialize_horizon_profile(text)
    assert restored.azimuths_deg == pytest.approx(profile.azimuths_deg)
    assert restored.heights_deg == pytest.approx(profile.heights_deg)


def test_serialize_format() -> None:
    profile = HorizonProfile(azimuths_deg=(0.0, 180.0), heights_deg=(1.0, 2.0))
    lines = serialize_horizon_profile(profile).splitlines()
    assert len(lines) == 2
    assert "\t" in lines[0]
    az, h = lines[0].split("\t")
    assert float(az) == pytest.approx(0.0)
    assert float(h) == pytest.approx(1.0)


def test_deserialize_skips_invalid_lines() -> None:
    text = "not\ta\tnumber\n45.0\t2.5\n90.0\t3.0\n"
    profile = deserialize_horizon_profile(text)
    assert profile.azimuths_deg == pytest.approx((45.0, 90.0))
    assert profile.heights_deg == pytest.approx((2.5, 3.0))


def test_deserialize_raises_on_too_few_points() -> None:
    with pytest.raises(HorizonDataError):
        deserialize_horizon_profile("45.0\t2.5\n")


def _monkeypatch_urlopen(monkeypatch: pytest.MonkeyPatch, side_effect: object) -> None:
    monkeypatch.setattr(
        "custom_components.adaptive_lighting_redux.horizon.urlopen",
        side_effect,
    )


def test_fetch_pvgis_raises_on_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(*_a: object, **_kw: object) -> None:
        raise HTTPError(url="", code=500, msg="Internal Server Error", hdrs=None, fp=None)  # type: ignore[arg-type]

    _monkeypatch_urlopen(monkeypatch, _raise)
    with pytest.raises(HorizonRequestError, match="HTTP 500"):
        fetch_pvgis_horizon(48.0, 16.0)


def test_fetch_pvgis_raises_on_url_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(*_a: object, **_kw: object) -> None:
        raise URLError("Name resolution failed")

    _monkeypatch_urlopen(monkeypatch, _raise)
    with pytest.raises(HorizonRequestError, match="Name resolution failed"):
        fetch_pvgis_horizon(48.0, 16.0)


def test_fetch_pvgis_raises_on_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(*_a: object, **_kw: object) -> None:
        raise TimeoutError

    _monkeypatch_urlopen(monkeypatch, _raise)
    with pytest.raises(HorizonRequestError, match="timed out"):
        fetch_pvgis_horizon(48.0, 16.0, timeout_seconds=5)


def test_fetch_pvgis_raises_on_bad_http_status(monkeypatch: pytest.MonkeyPatch) -> None:
    class BadStatusResponse:
        status = 404

        def __enter__(self) -> BadStatusResponse:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self) -> bytes:
            return b""

    _monkeypatch_urlopen(monkeypatch, lambda *_a, **_kw: BadStatusResponse())
    with pytest.raises(HorizonRequestError, match="404"):
        fetch_pvgis_horizon(48.0, 16.0)


def test_fetch_pvgis_raises_on_unicode_decode_error(monkeypatch: pytest.MonkeyPatch) -> None:
    class BadUtf8Response:
        status = 200

        def __enter__(self) -> BadUtf8Response:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self) -> bytes:
            return b"\xff\xfe"

    _monkeypatch_urlopen(monkeypatch, lambda *_a, **_kw: BadUtf8Response())
    with pytest.raises(HorizonDataError, match="UTF-8"):
        fetch_pvgis_horizon(48.0, 16.0)


def test_fetch_pvgis_raises_on_empty_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    class HeaderOnlyResponse:
        status = 200

        def __enter__(self) -> HeaderOnlyResponse:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self) -> bytes:
            return b"A\t\tH_hor\n"

    _monkeypatch_urlopen(monkeypatch, lambda *_a, **_kw: HeaderOnlyResponse())
    with pytest.raises(HorizonDataError, match="no usable horizon rows"):
        fetch_pvgis_horizon(48.0, 16.0)


def test_fetch_pvgis_raises_on_too_few_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = "A\t\tH_hor\n" + "\n".join(f"{i - 180:.1f}\t\t1.0" for i in range(7))

    class FewRowsResponse:
        status = 200

        def __enter__(self) -> FewRowsResponse:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self) -> bytes:
            return rows.encode()

    _monkeypatch_urlopen(monkeypatch, lambda *_a, **_kw: FewRowsResponse())
    with pytest.raises(HorizonDataError, match="only 7"):
        fetch_pvgis_horizon(48.0, 16.0)


def test_interpolate_equal_x_returns_y1() -> None:
    assert _interpolate(5.0, 5.0, 10.0, 5.0, 20.0) == pytest.approx(10.0)


def test_interpolate_crossing_time_equal_margins_returns_current() -> None:
    from datetime import UTC, datetime, timedelta

    t0 = datetime(2026, 6, 21, 6, 0, tzinfo=UTC)
    t1 = t0 + timedelta(seconds=60)
    result = _interpolate_crossing_time(t0, 1.0, t1, 1.0)
    assert result == t1


def test_interpolate_crossing_time_none_previous_returns_current() -> None:
    from datetime import UTC, datetime, timedelta

    t0 = datetime(2026, 6, 21, 6, 0, tzinfo=UTC)
    t1 = t0 + timedelta(seconds=60)
    result = _interpolate_crossing_time(t0, None, t1, 1.0)
    assert result == t1


def test_unique_sorted_pairs_deduplicates_and_sorts() -> None:
    pairs = [(90.0, 2.0), (45.0, 1.0), (90.0, 9.9), (180.0, 3.0)]
    result = _unique_sorted_pairs(pairs)
    assert result == ((45.0, 1.0), (90.0, 2.0), (180.0, 3.0))


def test_visible_sun_events_from_horizon_step_seconds_zero_raises() -> None:
    from datetime import date

    horizon = HorizonProfile(
        azimuths_deg=tuple(float(d) for d in range(0, 360, 45)),
        heights_deg=(0.0,) * 8,
    )
    with pytest.raises(ValueError, match="positive"):
        visible_sun_events_from_horizon(
            latitude=48.0,
            longitude=16.0,
            day=date(2026, 6, 21),
            timezone_name="UTC",
            horizon=horizon,
            step_seconds=0,
        )
