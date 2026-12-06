"""Pytest configuration and shared fixtures for Adaptive Lighting Redux tests."""

from __future__ import annotations

import pytest

from custom_components.adaptive_lighting_redux.sun_tracker import CurveConfig


@pytest.fixture
def default_sun_config() -> CurveConfig:
    return CurveConfig(
        min_color_temp=2700,
        max_color_temp=6500,
        min_brightness=1,
        max_brightness=100,
        sleep_color_temp=1000,
        sleep_brightness=1,
    )
