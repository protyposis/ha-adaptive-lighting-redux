"""Canonical sun-event identifiers and fallback chains.

Pure module: NO Home Assistant imports. Imported by config schema, resolver,
and controller to anchor sunrise/sunset configuration to a single source of
truth.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType


class SunEventId(StrEnum):
    """Identifier for a single solar event used as a sunrise/sunset anchor."""

    ASTRONOMICAL_DAWN = "astronomical_dawn"
    NAUTICAL_DAWN = "nautical_dawn"
    CIVIL_DAWN = "civil_dawn"
    BLUE_HOUR_START_MORNING = "blue_hour_start_morning"
    BLUE_HOUR_END_MORNING = "blue_hour_end_morning"
    GOLDEN_HOUR_START_MORNING = "golden_hour_start_morning"
    SUNRISE = "sunrise"
    GOLDEN_HOUR_END_MORNING = "golden_hour_end_morning"
    VISIBLE_SUNRISE = "visible_sunrise"

    GOLDEN_HOUR_START_EVENING = "golden_hour_start_evening"
    SUNSET = "sunset"
    GOLDEN_HOUR_END_EVENING = "golden_hour_end_evening"
    BLUE_HOUR_START_EVENING = "blue_hour_start_evening"
    BLUE_HOUR_END_EVENING = "blue_hour_end_evening"
    CIVIL_DUSK = "civil_dusk"
    NAUTICAL_DUSK = "nautical_dusk"
    ASTRONOMICAL_DUSK = "astronomical_dusk"
    VISIBLE_SUNSET = "visible_sunset"


# Chronological order (earliest -> latest). Used by the config-flow dropdowns
# so users see events in the order they actually occur during the day.
MORNING_EVENTS_CHRONOLOGICAL: tuple[SunEventId, ...] = (
    SunEventId.ASTRONOMICAL_DAWN,
    SunEventId.NAUTICAL_DAWN,
    SunEventId.CIVIL_DAWN,
    SunEventId.BLUE_HOUR_START_MORNING,
    SunEventId.BLUE_HOUR_END_MORNING,
    SunEventId.GOLDEN_HOUR_START_MORNING,
    SunEventId.SUNRISE,
    SunEventId.VISIBLE_SUNRISE,
    SunEventId.GOLDEN_HOUR_END_MORNING,
)

EVENING_EVENTS_CHRONOLOGICAL: tuple[SunEventId, ...] = (
    SunEventId.GOLDEN_HOUR_START_EVENING,
    SunEventId.VISIBLE_SUNSET,
    SunEventId.SUNSET,
    SunEventId.GOLDEN_HOUR_END_EVENING,
    SunEventId.BLUE_HOUR_START_EVENING,
    SunEventId.BLUE_HOUR_END_EVENING,
    SunEventId.CIVIL_DUSK,
    SunEventId.NAUTICAL_DUSK,
    SunEventId.ASTRONOMICAL_DUSK,
)

MORNING_EVENTS: frozenset[SunEventId] = frozenset(MORNING_EVENTS_CHRONOLOGICAL)
EVENING_EVENTS: frozenset[SunEventId] = frozenset(EVENING_EVENTS_CHRONOLOGICAL)


_MIRROR: Mapping[SunEventId, SunEventId] = MappingProxyType(
    {
        SunEventId.ASTRONOMICAL_DAWN: SunEventId.ASTRONOMICAL_DUSK,
        SunEventId.NAUTICAL_DAWN: SunEventId.NAUTICAL_DUSK,
        SunEventId.CIVIL_DAWN: SunEventId.CIVIL_DUSK,
        SunEventId.BLUE_HOUR_START_MORNING: SunEventId.BLUE_HOUR_END_EVENING,
        SunEventId.BLUE_HOUR_END_MORNING: SunEventId.BLUE_HOUR_START_EVENING,
        SunEventId.GOLDEN_HOUR_START_MORNING: SunEventId.GOLDEN_HOUR_END_EVENING,
        SunEventId.SUNRISE: SunEventId.SUNSET,
        SunEventId.GOLDEN_HOUR_END_MORNING: SunEventId.GOLDEN_HOUR_START_EVENING,
        SunEventId.VISIBLE_SUNRISE: SunEventId.VISIBLE_SUNSET,
        SunEventId.ASTRONOMICAL_DUSK: SunEventId.ASTRONOMICAL_DAWN,
        SunEventId.NAUTICAL_DUSK: SunEventId.NAUTICAL_DAWN,
        SunEventId.CIVIL_DUSK: SunEventId.CIVIL_DAWN,
        SunEventId.BLUE_HOUR_END_EVENING: SunEventId.BLUE_HOUR_START_MORNING,
        SunEventId.BLUE_HOUR_START_EVENING: SunEventId.BLUE_HOUR_END_MORNING,
        SunEventId.GOLDEN_HOUR_END_EVENING: SunEventId.GOLDEN_HOUR_START_MORNING,
        SunEventId.SUNSET: SunEventId.SUNRISE,
        SunEventId.GOLDEN_HOUR_START_EVENING: SunEventId.GOLDEN_HOUR_END_MORNING,
        SunEventId.VISIBLE_SUNSET: SunEventId.VISIBLE_SUNRISE,
    }
)


def mirror(event: SunEventId) -> SunEventId:
    """Return the morning/evening counterpart of *event*."""
    return _MIRROR[event]


_MORNING_BACKBONE: tuple[SunEventId, ...] = (
    SunEventId.GOLDEN_HOUR_END_MORNING,
    SunEventId.SUNRISE,
    SunEventId.CIVIL_DAWN,
    SunEventId.NAUTICAL_DAWN,
    SunEventId.ASTRONOMICAL_DAWN,
)

_EVENING_BACKBONE: tuple[SunEventId, ...] = (
    SunEventId.GOLDEN_HOUR_START_EVENING,
    SunEventId.SUNSET,
    SunEventId.CIVIL_DUSK,
    SunEventId.NAUTICAL_DUSK,
    SunEventId.ASTRONOMICAL_DUSK,
)


def _build_chain(event: SunEventId, backbone: tuple[SunEventId, ...]) -> tuple[SunEventId, ...]:
    if event in backbone:
        idx = backbone.index(event)
        return backbone[idx:]
    return (event, *backbone)


MORNING_FALLBACK_CHAIN: Mapping[SunEventId, tuple[SunEventId, ...]] = MappingProxyType(
    {event: _build_chain(event, _MORNING_BACKBONE) for event in MORNING_EVENTS}
)

EVENING_FALLBACK_CHAIN: Mapping[SunEventId, tuple[SunEventId, ...]] = MappingProxyType(
    {event: _build_chain(event, _EVENING_BACKBONE) for event in EVENING_EVENTS}
)
