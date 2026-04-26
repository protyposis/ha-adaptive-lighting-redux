"""Pytest configuration and shared fixtures for Adaptive Lighting Redux tests."""

# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingParameterType=false, reportMissingTypeArgument=false, reportAttributeAccessIssue=false, reportUnknownLambdaType=false, reportUntypedFunctionDecorator=false, reportAssignmentType=false
from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for path in (PROJECT_ROOT, PROJECT_ROOT / "custom_components"):
    path_str = str(path)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)


@pytest.fixture
def mock_solar_events():
    """Return a fixed set of solar events for deterministic testing."""
    from adaptive_lighting_redux.sun_tracker import SolarEvents

    base = datetime(2024, 6, 21, tzinfo=UTC)
    return SolarEvents(
        dawn=base.replace(hour=3, minute=30),
        sunrise=base.replace(hour=4, minute=0),
        noon=base.replace(hour=12, minute=0),
        sunset=base.replace(hour=20, minute=0),
        dusk=base.replace(hour=20, minute=30),
    )


@pytest.fixture
def default_sun_config():
    """Return a default SunConfig for testing."""
    from adaptive_lighting_redux.sun_tracker import SunConfig

    return SunConfig(
        min_color_temp=2700,
        max_color_temp=6500,
        min_brightness=1,
        max_brightness=100,
        sleep_color_temp=1000,
        sleep_brightness=1,
        sunrise_offset_minutes=0,
        sunset_offset_minutes=0,
        brightness_mode="default",
    )
