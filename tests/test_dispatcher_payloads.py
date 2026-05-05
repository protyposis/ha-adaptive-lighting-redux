# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownVariableType=false

from __future__ import annotations

from datetime import UTC, datetime

from custom_components.adaptive_lighting_redux.dispatcher import ControllerTick
from custom_components.adaptive_lighting_redux.sun_tracker import SolarEvents


def _events() -> SolarEvents:
    base = datetime(2024, 6, 21, tzinfo=UTC)
    return SolarEvents(
        dawn=base.replace(hour=4),
        sunrise=base.replace(hour=5),
        noon=base.replace(hour=12),
        sunset=base.replace(hour=20),
        dusk=base.replace(hour=21),
    )


def test_controller_tick_carries_sun_elevation_deg():
    tick = ControllerTick(
        now=datetime(2024, 6, 21, 12, tzinfo=UTC),
        solar_events=_events(),
        transition=45,
        sun_position=1.0,
        sun_elevation_deg=62.5,
    )
    assert tick.sun_elevation_deg == 62.5


def test_controller_tick_sun_elevation_deg_can_be_negative():
    tick = ControllerTick(
        now=datetime(2024, 6, 21, 0, tzinfo=UTC),
        solar_events=_events(),
        transition=45,
        sun_position=-1.0,
        sun_elevation_deg=-18.0,
    )
    assert tick.sun_elevation_deg == -18.0
