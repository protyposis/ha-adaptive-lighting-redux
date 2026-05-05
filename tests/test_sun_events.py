"""Tests for the SunEventId enum and event categorisation."""

from __future__ import annotations

import pytest

from custom_components.adaptive_lighting_redux.sun_events import (
    EVENING_EVENTS,
    EVENING_FALLBACK_CHAIN,
    MORNING_EVENTS,
    MORNING_FALLBACK_CHAIN,
    SunEventId,
    mirror,
)

ALL_MORNING_VALUES = (
    "astronomical_dawn",
    "nautical_dawn",
    "civil_dawn",
    "blue_hour_start_morning",
    "blue_hour_end_morning",
    "golden_hour_start_morning",
    "sunrise",
    "golden_hour_end_morning",
    "visible_sunrise",
)

ALL_EVENING_VALUES = (
    "golden_hour_start_evening",
    "sunset",
    "golden_hour_end_evening",
    "blue_hour_start_evening",
    "blue_hour_end_evening",
    "civil_dusk",
    "nautical_dusk",
    "astronomical_dusk",
    "visible_sunset",
)


def test_all_18_members_present_with_exact_string_values() -> None:
    """All 18 SunEventId members exist with the documented string values."""
    actual = {member.value for member in SunEventId}
    expected = set(ALL_MORNING_VALUES) | set(ALL_EVENING_VALUES)
    assert actual == expected
    assert len(actual) == 18


def test_morning_events_contains_nine_disjoint_members() -> None:
    """MORNING_EVENTS holds exactly the nine morning members."""
    assert isinstance(MORNING_EVENTS, frozenset)
    assert len(MORNING_EVENTS) == 9
    assert {e.value for e in MORNING_EVENTS} == set(ALL_MORNING_VALUES)


def test_evening_events_contains_nine_disjoint_members() -> None:
    """EVENING_EVENTS holds exactly the nine evening members."""
    assert isinstance(EVENING_EVENTS, frozenset)
    assert len(EVENING_EVENTS) == 9
    assert {e.value for e in EVENING_EVENTS} == set(ALL_EVENING_VALUES)


def test_morning_and_evening_are_disjoint_and_union_is_all() -> None:
    """The morning and evening sets partition the enum exactly."""
    assert MORNING_EVENTS.isdisjoint(EVENING_EVENTS)
    assert set(SunEventId) == (MORNING_EVENTS | EVENING_EVENTS)


def test_morning_fallback_chain_for_golden_hour_end_morning_ends_in_astronomical_dawn() -> None:
    """The fallback chain narrows to the broadest astronomical event last."""
    chain = MORNING_FALLBACK_CHAIN[SunEventId.GOLDEN_HOUR_END_MORNING]
    assert isinstance(chain, tuple)
    assert chain[0] == SunEventId.GOLDEN_HOUR_END_MORNING
    assert chain[-1] == SunEventId.ASTRONOMICAL_DAWN
    assert all(e in MORNING_EVENTS for e in chain)


def test_evening_fallback_chain_for_golden_hour_start_evening_ends_in_astronomical_dusk() -> None:
    """The evening fallback mirrors the morning chain semantics."""
    chain = EVENING_FALLBACK_CHAIN[SunEventId.GOLDEN_HOUR_START_EVENING]
    assert isinstance(chain, tuple)
    assert chain[0] == SunEventId.GOLDEN_HOUR_START_EVENING
    assert chain[-1] == SunEventId.ASTRONOMICAL_DUSK
    assert all(e in EVENING_EVENTS for e in chain)


def test_every_morning_event_has_a_fallback_chain() -> None:
    """All morning events are keys in MORNING_FALLBACK_CHAIN."""
    assert set(MORNING_FALLBACK_CHAIN.keys()) == MORNING_EVENTS


def test_every_evening_event_has_a_fallback_chain() -> None:
    """All evening events are keys in EVENING_FALLBACK_CHAIN."""
    assert set(EVENING_FALLBACK_CHAIN.keys()) == EVENING_EVENTS


def test_fallback_chain_first_element_is_the_key() -> None:
    """Each chain begins with its own key (chosen event tried first)."""
    for key, chain in MORNING_FALLBACK_CHAIN.items():
        assert chain[0] == key
    for key, chain in EVENING_FALLBACK_CHAIN.items():
        assert chain[0] == key


def test_mirror_swaps_sunrise_and_sunset() -> None:
    """mirror() swaps morning/evening counterparts symmetrically."""
    assert mirror(SunEventId.SUNRISE) == SunEventId.SUNSET
    assert mirror(SunEventId.SUNSET) == SunEventId.SUNRISE


def test_mirror_swaps_dawn_and_dusk() -> None:
    """mirror() handles dawn/dusk pairings."""
    assert mirror(SunEventId.ASTRONOMICAL_DAWN) == SunEventId.ASTRONOMICAL_DUSK
    assert mirror(SunEventId.NAUTICAL_DAWN) == SunEventId.NAUTICAL_DUSK
    assert mirror(SunEventId.CIVIL_DAWN) == SunEventId.CIVIL_DUSK


def test_mirror_swaps_visible_pair() -> None:
    """mirror() handles the horizon-aware visible pair."""
    assert mirror(SunEventId.VISIBLE_SUNRISE) == SunEventId.VISIBLE_SUNSET
    assert mirror(SunEventId.VISIBLE_SUNSET) == SunEventId.VISIBLE_SUNRISE


def test_mirror_swaps_golden_and_blue_hour_pairs() -> None:
    """mirror() handles golden hour and blue hour pairings."""
    assert mirror(SunEventId.GOLDEN_HOUR_START_MORNING) == SunEventId.GOLDEN_HOUR_END_EVENING
    assert mirror(SunEventId.GOLDEN_HOUR_END_MORNING) == SunEventId.GOLDEN_HOUR_START_EVENING
    assert mirror(SunEventId.BLUE_HOUR_START_MORNING) == SunEventId.BLUE_HOUR_END_EVENING
    assert mirror(SunEventId.BLUE_HOUR_END_MORNING) == SunEventId.BLUE_HOUR_START_EVENING


def test_mirror_is_an_involution_for_every_member() -> None:
    """mirror(mirror(x)) == x for all 18 members."""
    for member in SunEventId:
        assert mirror(mirror(member)) == member


def test_sun_event_id_is_a_string_enum() -> None:
    """SunEventId members are usable as plain strings (StrEnum)."""
    assert SunEventId.SUNRISE == "sunrise"
    assert str(SunEventId.SUNSET) == "sunset"


@pytest.mark.parametrize("value", [*ALL_MORNING_VALUES, *ALL_EVENING_VALUES])
def test_sun_event_id_round_trip_from_string(value: str) -> None:
    """Every documented string value reconstructs the matching enum member."""
    assert SunEventId(value).value == value
