from __future__ import annotations

from datetime import UTC, datetime

from custom_components.adaptive_lighting_redux.daylight_control import DaylightWindow
from custom_components.adaptive_lighting_redux.dispatcher import ControllerTick
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues, SolarEvents


def _events() -> SolarEvents:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    return SolarEvents(
        dawn=base.replace(hour=4),
        sunrise=base.replace(hour=5),
        noon=base.replace(hour=12),
        sunset=base.replace(hour=20),
        dusk=base.replace(hour=21),
    )


def _daylight_window() -> DaylightWindow:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    return DaylightWindow(
        effective_dawn=base.replace(hour=5),
        effective_sunrise=base.replace(hour=6),
        effective_sunset=base.replace(hour=20),
        effective_dusk=base.replace(hour=21),
    )


def test_controller_tick_carries_sun_elevation_deg() -> None:
    now = datetime(2024, 6, 21, 12, tzinfo=UTC)
    tick = ControllerTick(
        now=now,
        clock=lambda: now,
        adaptation_time=now,
        adaptive_values=AdaptiveValues(100, 5500, 1),
        solar_events=_events(),
        transition=45,
        sun_position=1.0,
        sun_elevation_deg=62.5,
        daylight_window_user=None,
    )
    assert tick.sun_elevation_deg == 62.5


def test_controller_tick_sun_elevation_deg_can_be_negative() -> None:
    now = datetime(2024, 6, 21, 0, tzinfo=UTC)
    tick = ControllerTick(
        now=now,
        clock=lambda: now,
        adaptation_time=now,
        adaptive_values=AdaptiveValues(10, 2700, -1),
        solar_events=_events(),
        transition=45,
        sun_position=-1.0,
        sun_elevation_deg=-18.0,
        daylight_window_user=None,
    )
    assert tick.sun_elevation_deg == -18.0


def test_controller_tick_daylight_window_user_can_be_set() -> None:
    window = _daylight_window()
    now = datetime(2024, 6, 21, 12, tzinfo=UTC)
    tick = ControllerTick(
        now=now,
        clock=lambda: now,
        adaptation_time=now,
        adaptive_values=AdaptiveValues(100, 5500, 1),
        solar_events=_events(),
        transition=45,
        sun_position=1.0,
        sun_elevation_deg=62.5,
        daylight_window_user=window,
    )
    assert tick.daylight_window_user is window
