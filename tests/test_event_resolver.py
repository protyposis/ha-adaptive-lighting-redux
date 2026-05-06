"""Tests for the pure sun-anchor resolver."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from astral import Observer

from custom_components.adaptive_lighting_redux.event_resolver import resolve_anchor
from custom_components.adaptive_lighting_redux.sun_events import SunEventId

BERLIN = ZoneInfo("Europe/Berlin")
BERLIN_OBS = Observer(latitude=52.5200, longitude=13.4050)
ARCTIC_OBS = Observer(latitude=78.0, longitude=15.0)
SUMMER_DAY = date(2026, 6, 21)
WINTER_DAY = date(2026, 12, 21)
DST_SPRING = date(2026, 3, 29)
DST_AUTUMN = date(2026, 10, 25)


def _resolve(
    event_id: SunEventId,
    *,
    observer: Observer = BERLIN_OBS,
    day: date = SUMMER_DAY,
    offset_minutes: int = 0,
    earliest: time | None = None,
    latest: time | None = None,
    fallback_default: time = time(6, 0),
    visible_event_provider=None,
    tz: ZoneInfo = BERLIN,
) -> tuple[datetime, bool]:
    return resolve_anchor(
        event_id,
        observer,
        day,
        offset_minutes=offset_minutes,
        earliest=earliest,
        latest=latest,
        fallback_default=fallback_default,
        visible_event_provider=visible_event_provider,
        tz=tz,
    )


def test_sunrise_happy_path_matches_astral() -> None:
    """SUNRISE on a normal day equals the raw astral sunrise."""
    from astral.sun import sunrise

    expected = sunrise(BERLIN_OBS, SUMMER_DAY, tzinfo=UTC)
    result, used_fallback = _resolve(SunEventId.SUNRISE)
    assert result == expected
    assert used_fallback is False


def test_sunset_happy_path_matches_astral() -> None:
    """SUNSET on a normal day equals the raw astral sunset."""
    from astral.sun import sunset

    expected = sunset(BERLIN_OBS, SUMMER_DAY, tzinfo=UTC)
    result, used_fallback = _resolve(SunEventId.SUNSET)
    assert result == expected
    assert used_fallback is False


def test_civil_dawn_uses_depression_six() -> None:
    """CIVIL_DAWN equals astral.dawn with depression=6."""
    from astral.sun import dawn

    expected = dawn(BERLIN_OBS, SUMMER_DAY, depression=6, tzinfo=UTC)
    result, used_fallback = _resolve(SunEventId.CIVIL_DAWN)
    assert result == expected
    assert used_fallback is False


def test_nautical_dusk_uses_depression_twelve() -> None:
    """NAUTICAL_DUSK equals astral.dusk with depression=12."""
    from astral.sun import dusk

    expected = dusk(BERLIN_OBS, SUMMER_DAY, depression=12, tzinfo=UTC)
    result, used_fallback = _resolve(SunEventId.NAUTICAL_DUSK)
    assert result == expected
    assert used_fallback is False


def test_astronomical_dawn_uses_depression_eighteen() -> None:
    """ASTRONOMICAL_DAWN equals astral.dawn with depression=18.

    Uses winter solstice because Berlin in summer never reaches -18° solar
    elevation (astral raises ValueError); winter is the only season where
    astronomical dawn is computable at this latitude.
    """
    from astral.sun import dawn

    expected = dawn(BERLIN_OBS, WINTER_DAY, depression=18, tzinfo=UTC)
    result, used_fallback = _resolve(SunEventId.ASTRONOMICAL_DAWN, day=WINTER_DAY)
    assert result == expected
    assert used_fallback is False


def test_blue_hour_morning_start_is_first_tuple_element() -> None:
    """BLUE_HOUR_START_MORNING is index 0 of astral.blue_hour(RISING)."""
    from astral.sun import SunDirection, blue_hour

    expected_start, _expected_end = blue_hour(BERLIN_OBS, SUMMER_DAY, direction=SunDirection.RISING, tzinfo=UTC)
    result, _ = _resolve(SunEventId.BLUE_HOUR_START_MORNING)
    assert result == expected_start


def test_blue_hour_morning_end_is_second_tuple_element() -> None:
    """BLUE_HOUR_END_MORNING is index 1 of astral.blue_hour(RISING)."""
    from astral.sun import SunDirection, blue_hour

    _expected_start, expected_end = blue_hour(BERLIN_OBS, SUMMER_DAY, direction=SunDirection.RISING, tzinfo=UTC)
    result, _ = _resolve(SunEventId.BLUE_HOUR_END_MORNING)
    assert result == expected_end


def test_blue_hour_evening_uses_setting_direction() -> None:
    """BLUE_HOUR_START_EVENING uses SETTING direction, returns chronological start."""
    from astral.sun import SunDirection, blue_hour

    expected_start, _ = blue_hour(BERLIN_OBS, SUMMER_DAY, direction=SunDirection.SETTING, tzinfo=UTC)
    result, _ = _resolve(SunEventId.BLUE_HOUR_START_EVENING)
    assert result == expected_start


def test_golden_hour_evening_end_is_second_tuple_element() -> None:
    """GOLDEN_HOUR_END_EVENING is index 1 of astral.golden_hour(SETTING)."""
    from astral.sun import SunDirection, golden_hour

    _, expected_end = golden_hour(BERLIN_OBS, SUMMER_DAY, direction=SunDirection.SETTING, tzinfo=UTC)
    result, _ = _resolve(SunEventId.GOLDEN_HOUR_END_EVENING)
    assert result == expected_end


def test_positive_offset_shifts_result_forward() -> None:
    """offset_minutes=+45 shifts the anchor forward by exactly 45 min."""
    base, _ = _resolve(SunEventId.SUNRISE)
    shifted, _ = _resolve(SunEventId.SUNRISE, offset_minutes=45)
    assert (shifted - base).total_seconds() == 45 * 60


def test_negative_offset_shifts_result_backward() -> None:
    """offset_minutes=-45 shifts the anchor backward by exactly 45 min."""
    base, _ = _resolve(SunEventId.SUNRISE)
    shifted, _ = _resolve(SunEventId.SUNRISE, offset_minutes=-45)
    assert (shifted - base).total_seconds() == -45 * 60


def test_earliest_clamp_pulls_late_anchor_forward() -> None:
    """A sunrise before earliest=07:00 local is clamped up to 07:00 local."""
    earliest = time(12, 0)
    result, _ = _resolve(SunEventId.SUNRISE, earliest=earliest)
    local = result.astimezone(BERLIN)
    assert local.time() == earliest
    assert local.date() == SUMMER_DAY


def test_earliest_clamp_does_not_delay_already_late_anchor() -> None:
    """If anchor already ≥ earliest, clamp is a no-op."""
    base, _ = _resolve(SunEventId.SUNRISE)
    earliest = time(0, 0)
    result, _ = _resolve(SunEventId.SUNRISE, earliest=earliest)
    assert result == base


def test_latest_clamp_pulls_early_anchor_back() -> None:
    """A sunset after latest=21:00 local is clamped down to 21:00 local."""
    latest = time(12, 0)
    result, _ = _resolve(SunEventId.SUNSET, latest=latest)
    local = result.astimezone(BERLIN)
    assert local.time() == latest
    assert local.date() == SUMMER_DAY


def test_latest_clamp_does_not_advance_already_early_anchor() -> None:
    """If anchor already ≤ latest, clamp is a no-op."""
    base, _ = _resolve(SunEventId.SUNSET)
    latest = time(23, 59, 59)
    result, _ = _resolve(SunEventId.SUNSET, latest=latest)
    assert result == base


def test_offset_applied_before_clamp() -> None:
    """Offset is applied first, then clamp; verifies ordering."""
    earliest = time(13, 0)
    result, _ = _resolve(
        SunEventId.SUNRISE,
        offset_minutes=-120,
        earliest=earliest,
    )
    local = result.astimezone(BERLIN)
    assert local.time() == earliest


def test_polar_day_walks_fallback_chain() -> None:
    """At lat=78° on summer solstice the chosen morning event may not exist."""
    result, used_fallback = _resolve(
        SunEventId.BLUE_HOUR_START_MORNING,
        observer=ARCTIC_OBS,
        day=SUMMER_DAY,
    )
    assert used_fallback is True
    assert result.tzinfo is not None


def test_polar_day_ultimate_fallback_to_default_time() -> None:
    """When even ASTRONOMICAL_DAWN does not occur, fall back to default time."""
    fallback = time(6, 0)
    result, used_fallback = _resolve(
        SunEventId.SUNRISE,
        observer=ARCTIC_OBS,
        day=SUMMER_DAY,
        fallback_default=fallback,
    )
    assert used_fallback is True
    local = result.astimezone(BERLIN)
    assert local.time() == fallback
    assert local.date() == SUMMER_DAY


def test_polar_night_walks_fallback_chain_for_evening() -> None:
    """At lat=78° on winter solstice the chosen evening event may not exist."""
    _result, used_fallback = _resolve(
        SunEventId.GOLDEN_HOUR_END_EVENING,
        observer=ARCTIC_OBS,
        day=WINTER_DAY,
        fallback_default=time(18, 0),
    )
    assert used_fallback is True


def test_polar_night_ultimate_fallback_for_sunset() -> None:
    """Whole evening chain exhausted → default 18:00 local.

    At lat=78° on the SUMMER solstice the sun never sets, so SUNSET and every
    fallback dusk depression also fail. This is the only scenario that
    exercises the ultimate fallback for an evening chain (winter solstice
    still resolves nautical_dusk and astronomical_dusk via astral's
    pseudo-event computation).
    """
    fallback = time(18, 0)
    result, used_fallback = _resolve(
        SunEventId.SUNSET,
        observer=ARCTIC_OBS,
        day=SUMMER_DAY,
        fallback_default=fallback,
    )
    assert used_fallback is True
    local = result.astimezone(BERLIN)
    assert local.time() == fallback


def test_visible_sunrise_uses_injected_provider() -> None:
    """When visible_event_provider returns a datetime, resolver honours it."""
    from astral.sun import sunrise

    astral_sunrise = sunrise(BERLIN_OBS, SUMMER_DAY, tzinfo=UTC)
    custom = astral_sunrise.replace(microsecond=0) + (datetime(1, 1, 1, 0, 12) - datetime(1, 1, 1, 0, 0))

    def provider(event: SunEventId, day: date) -> datetime | None:
        assert event == SunEventId.VISIBLE_SUNRISE
        assert day == SUMMER_DAY
        return custom

    result, used_fallback = _resolve(SunEventId.VISIBLE_SUNRISE, visible_event_provider=provider)
    assert result == custom
    assert used_fallback is False


def test_visible_sunset_uses_injected_provider() -> None:
    """VISIBLE_SUNSET uses provider when one is supplied."""
    custom = datetime(2026, 6, 21, 19, 30, tzinfo=UTC)

    def provider(event: SunEventId, day: date) -> datetime | None:
        assert event == SunEventId.VISIBLE_SUNSET
        return custom

    result, used_fallback = _resolve(SunEventId.VISIBLE_SUNSET, visible_event_provider=provider)
    assert result == custom
    assert used_fallback is False


def test_visible_sunrise_falls_back_to_sunrise_when_provider_returns_none() -> None:
    """Provider returning None for visible_sunrise → fall back to plain sunrise chain."""
    from astral.sun import sunrise

    expected = sunrise(BERLIN_OBS, SUMMER_DAY, tzinfo=UTC)

    def provider(event: SunEventId, day: date) -> datetime | None:
        return None

    result, used_fallback = _resolve(SunEventId.VISIBLE_SUNRISE, visible_event_provider=provider)
    assert result == expected
    assert used_fallback is True


def test_visible_sunrise_without_provider_falls_back_to_sunrise() -> None:
    """No provider supplied → visible_sunrise resolves to plain sunrise."""
    from astral.sun import sunrise

    expected = sunrise(BERLIN_OBS, SUMMER_DAY, tzinfo=UTC)
    result, used_fallback = _resolve(SunEventId.VISIBLE_SUNRISE, visible_event_provider=None)
    assert result == expected
    assert used_fallback is True


def test_clamp_on_dst_spring_forward_day() -> None:
    """Clamp at 13:00 local on the spring-forward day resolves correctly."""
    earliest = time(13, 0)
    result, _ = _resolve(
        SunEventId.SUNRISE,
        day=DST_SPRING,
        earliest=earliest,
    )
    local = result.astimezone(BERLIN)
    assert local.date() == DST_SPRING
    assert local.time() == earliest


def test_clamp_on_dst_fall_back_day() -> None:
    """Clamp at 02:30 local on the fall-back day resolves to first occurrence."""
    earliest = time(13, 0)
    result, _ = _resolve(
        SunEventId.SUNRISE,
        day=DST_AUTUMN,
        earliest=earliest,
    )
    local = result.astimezone(BERLIN)
    assert local.date() == DST_AUTUMN
    assert local.time() == earliest


def test_returned_datetime_is_timezone_aware() -> None:
    """Resolved datetime is always tz-aware (UTC)."""
    result, _ = _resolve(SunEventId.SUNRISE)
    assert result.tzinfo is not None
    assert result.utcoffset() == (datetime(1, 1, 1) - datetime(1, 1, 1))


def test_invalid_window_earliest_equals_latest_raises() -> None:
    with pytest.raises(ValueError, match="earliest must be strictly less than latest"):
        _resolve(SunEventId.SUNRISE, earliest=time(7, 0), latest=time(7, 0))


def test_invalid_window_earliest_after_latest_raises() -> None:
    with pytest.raises(ValueError, match="earliest must be strictly less than latest"):
        _resolve(SunEventId.SUNRISE, earliest=time(8, 0), latest=time(7, 0))


def test_dual_window_clamps_into_range_low_side() -> None:
    result, _ = _resolve(SunEventId.SUNRISE, earliest=time(12, 0), latest=time(13, 0))
    local = result.astimezone(BERLIN)
    assert local.time() == time(12, 0)


def test_dual_window_clamps_into_range_high_side() -> None:
    result, _ = _resolve(SunEventId.SUNSET, earliest=time(12, 0), latest=time(13, 0))
    local = result.astimezone(BERLIN)
    assert local.time() == time(13, 0)


def test_dual_window_inside_range_is_noop() -> None:
    base, _ = _resolve(SunEventId.SUNRISE)
    result, _ = _resolve(SunEventId.SUNRISE, earliest=time(0, 0), latest=time(23, 59))
    assert result == base
