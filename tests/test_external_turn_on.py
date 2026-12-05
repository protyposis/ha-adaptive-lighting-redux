from __future__ import annotations

import pytest

from custom_components.adaptive_lighting_redux.external_turn_on import (
    BRIGHTNESS_TOLERANCE,
    COLOR_TEMP_TOLERANCE_KELVIN,
    ExternalTurnOnDecision,
    classify_external_turn_on,
)


def test_cold_start_no_cache_returns_no_manual_flags() -> None:
    result = classify_external_turn_on({"brightness": 150}, None)
    assert result == ExternalTurnOnDecision(brightness_manual=False, color_manual=False)


def test_cold_start_with_brightness_and_color_in_reported() -> None:
    result = classify_external_turn_on({"brightness": 200, "hs_color": [120, 80]}, None)
    assert result == ExternalTurnOnDecision(brightness_manual=False, color_manual=False)


def test_brightness_within_tolerance_not_manual() -> None:
    result = classify_external_turn_on(
        {"brightness": 203},
        {"brightness": 200},
    )
    assert result.brightness_manual is False


def test_brightness_at_tolerance_boundary_not_manual() -> None:
    result = classify_external_turn_on(
        {"brightness": 205},
        {"brightness": 200},
    )
    assert result.brightness_manual is False
    assert abs(205 - 200) == BRIGHTNESS_TOLERANCE


def test_brightness_just_outside_tolerance_is_manual() -> None:
    result = classify_external_turn_on(
        {"brightness": 206},
        {"brightness": 200},
    )
    assert result.brightness_manual is True


def test_brightness_reported_but_not_cached_is_manual() -> None:
    result = classify_external_turn_on(
        {"brightness": 200, "color_temp_kelvin": 4000},
        {"color_temp_kelvin": 4000},
    )
    assert result.brightness_manual is True


def test_brightness_cached_but_not_reported_is_not_manual() -> None:
    result = classify_external_turn_on(
        {},
        {"brightness": 200},
    )
    assert result.brightness_manual is False


def test_color_temp_within_tolerance_not_manual() -> None:
    result = classify_external_turn_on(
        {"color_temp_kelvin": 4040},
        {"color_temp_kelvin": 4000},
    )
    assert result.color_manual is False
    assert abs(4040 - 4000) <= COLOR_TEMP_TOLERANCE_KELVIN


def test_color_temp_just_outside_tolerance_is_manual() -> None:
    result = classify_external_turn_on(
        {"color_temp_kelvin": 4060},
        {"color_temp_kelvin": 4000},
    )
    assert result.color_manual is True


def test_hs_color_reported_marks_color_manual() -> None:
    result = classify_external_turn_on(
        {"hs_color": [120.0, 80.0], "color_temp_kelvin": 4000, "color_mode": "hs"},
        {"color_temp_kelvin": 4000},
    )
    assert result.color_manual is True


def test_rgb_color_reported_marks_color_manual() -> None:
    result = classify_external_turn_on(
        {"rgb_color": [255, 100, 50], "color_mode": "rgb"},
        {"color_temp_kelvin": 4000},
    )
    assert result.color_manual is True


def test_brightness_and_color_independent() -> None:
    result = classify_external_turn_on(
        {"brightness": 100, "color_temp_kelvin": 4010},
        {"brightness": 200, "color_temp_kelvin": 4000},
    )
    assert result.brightness_manual is True
    assert result.color_manual is False


def test_ct_only_light_with_derived_hs_xy_attrs_not_flagged_color_manual() -> None:
    result = classify_external_turn_on(
        {
            "brightness": 77,
            "color_temp_kelvin": 4000,
            "color_mode": "color_temp",
            "hs_color": [27.0, 57.0],
            "xy_color": [0.42, 0.39],
            "rgb_color": [255, 167, 109],
        },
        {"brightness": 77, "color_temp_kelvin": 4000},
    )
    assert result.color_manual is False
    assert result.brightness_manual is False


def test_rgbw_post_al_rgb_color_matches_cache_not_manual() -> None:
    result = classify_external_turn_on(
        {
            "brightness": 200,
            "color_mode": "rgbw",
            "rgb_color": [255, 167, 109],
            "rgbw_color": [255, 100, 0, 200],
        },
        {"brightness": 200, "rgb_color": [255, 167, 109]},
    )
    assert result.color_manual is False
    assert result.brightness_manual is False


def test_rgbw_post_al_rgb_color_within_tolerance_not_manual() -> None:
    result = classify_external_turn_on(
        {
            "color_mode": "rgbw",
            "rgb_color": [250, 170, 115],
            "rgbw_color": [255, 100, 0, 200],
        },
        {"rgb_color": [255, 167, 109]},
    )
    assert result.color_manual is False


def test_rgbw_post_al_user_changed_rgb_is_manual() -> None:
    result = classify_external_turn_on(
        {
            "color_mode": "rgbw",
            "rgb_color": [50, 50, 255],
            "rgbw_color": [50, 50, 255, 0],
        },
        {"rgb_color": [255, 167, 109]},
    )
    assert result.color_manual is True


def test_cached_rgb_color_reported_only_rgbw_color_not_manual() -> None:
    result = classify_external_turn_on(
        {
            "color_mode": "rgbw",
            "rgbw_color": [255, 100, 0, 200],
        },
        {"rgb_color": [255, 167, 109]},
    )
    assert result.color_manual is False


@pytest.mark.parametrize(
    ("reported", "cached", "manual"),
    [
        ({}, {"color_temp_kelvin": 4000}, False),
        ({"color_temp_kelvin": 4060}, {"color_temp_kelvin": 4000, "rgb_color": [255, 0, 0]}, True),
        ({"hs_color": [120.0, 81.0]}, {"hs_color": [120.0, 80.0]}, False),
        ({"xy_color": [0.42, 0.39]}, {"xy_color": [0.39, 0.39]}, True),
        ({"rgb_color": [255, 0]}, {"rgb_color": [255, 0, 0]}, True),
        ({"rgb_color": 255}, {"rgb_color": [255, 0, 0]}, True),
    ],
)
def test_cached_color_handles_reported_color_variants(
    reported: dict[str, object], cached: dict[str, object], manual: bool
) -> None:
    assert classify_external_turn_on(reported, cached).color_manual is manual
