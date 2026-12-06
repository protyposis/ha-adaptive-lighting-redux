"""Unit tests for CapabilityChecker and LightCapabilities — no HA needed."""

from __future__ import annotations

from custom_components.adaptive_lighting_redux.capability_checker import (
    CM_BRIGHTNESS,
    CM_COLOR_TEMP,
    CM_HS,
    CM_ONOFF,
    CM_RGB,
    CapabilityChecker,
    LightCapabilities,
)


def caps(entity_id: str = "light.test", modes: list[str] | None = None) -> LightCapabilities:
    return LightCapabilities.from_state_attributes(
        entity_id,
        {"supported_color_modes": modes or []},
    )


# ── LightCapabilities.from_state_attributes ───────────────────────────────────


def test_empty_modes_is_onoff_only() -> None:
    c = caps(modes=[])
    assert c.is_onoff_only
    assert not c.supports_brightness
    assert not c.supports_color
    assert not c.supports_color_temp


def test_onoff_only() -> None:
    c = caps(modes=[CM_ONOFF])
    assert c.is_onoff_only
    assert not c.supports_brightness


def test_brightness_mode() -> None:
    c = caps(modes=[CM_BRIGHTNESS])
    assert c.supports_brightness
    assert not c.supports_color_temp
    assert not c.supports_color
    assert not c.is_onoff_only


def test_color_temp_mode() -> None:
    c = caps(modes=[CM_COLOR_TEMP])
    assert c.supports_brightness  # CT implies brightness
    assert c.supports_color_temp
    assert not c.supports_color


def test_hs_mode() -> None:
    c = caps(modes=[CM_HS])
    assert c.supports_brightness
    assert c.supports_color
    assert c.supports_color_temp  # HA emulates CT via hs_color


def test_rgb_mode() -> None:
    c = caps(modes=[CM_RGB])
    assert c.supports_color
    assert c.supports_color_temp  # HA emulates CT via rgb_color


def test_rgbw_mode_implies_color_temp() -> None:
    from custom_components.adaptive_lighting_redux.capability_checker import CM_RGBW

    c = caps(modes=[CM_RGBW])
    assert c.supports_color
    assert c.supports_color_temp


def test_rgbww_mode_implies_color_temp() -> None:
    from custom_components.adaptive_lighting_redux.capability_checker import CM_RGBWW

    c = caps(modes=[CM_RGBWW])
    assert c.supports_color
    assert c.supports_color_temp


def test_xy_mode_implies_color_temp() -> None:
    from custom_components.adaptive_lighting_redux.capability_checker import CM_XY

    c = caps(modes=[CM_XY])
    assert c.supports_color
    assert c.supports_color_temp


def test_combined_ct_and_hs() -> None:
    c = caps(modes=[CM_COLOR_TEMP, CM_HS])
    assert c.supports_color_temp
    assert c.supports_color
    assert c.supports_brightness


# ── adaptation_hints ──────────────────────────────────────────────────────────


def test_adaptation_hints_onoff_only() -> None:
    c = caps(modes=[CM_ONOFF])
    hints = c.adaptation_hints()
    assert "brightness" in hints
    assert "color_temperature" in hints
    assert "color" in hints


def test_adaptation_hints_full_color() -> None:
    c = caps(modes=[CM_COLOR_TEMP, CM_HS])
    hints = c.adaptation_hints()
    assert "brightness" not in hints
    assert "color_temperature" not in hints
    assert "color" not in hints


def test_adaptation_hints_brightness_only() -> None:
    c = caps(modes=[CM_BRIGHTNESS])
    hints = c.adaptation_hints()
    assert "brightness" not in hints
    assert "color_temperature" in hints
    assert "color" in hints


# ── CapabilityChecker cache ───────────────────────────────────────────────────


def test_checker_cache_miss_returns_none() -> None:
    checker = CapabilityChecker()
    assert checker.get_cached("light.unknown") is None


def test_checker_update_and_retrieve() -> None:
    checker = CapabilityChecker()
    caps_result = checker.update_from_attributes("light.living_room", {"supported_color_modes": [CM_COLOR_TEMP]})
    assert caps_result.supports_color_temp
    cached = checker.get_cached("light.living_room")
    assert cached is not None
    assert cached.supports_color_temp


def test_checker_remove() -> None:
    checker = CapabilityChecker()
    checker.update_from_attributes("light.foo", {"supported_color_modes": [CM_BRIGHTNESS]})
    checker.remove("light.foo")
    assert checker.get_cached("light.foo") is None


def test_none_modes_attribute_is_onoff_only() -> None:
    c = LightCapabilities.from_state_attributes("light.test", {"supported_color_modes": None})
    assert c.is_onoff_only
    assert not c.supports_brightness


def test_missing_modes_attribute_is_onoff_only() -> None:
    c = LightCapabilities.from_state_attributes("light.test", {})
    assert c.is_onoff_only
    assert not c.supports_brightness


def test_colormode_enum_objects_normalized_to_strings() -> None:
    from homeassistant.components.light.const import ColorMode

    c = LightCapabilities.from_state_attributes(
        "light.test",
        {"supported_color_modes": {ColorMode.COLOR_TEMP, ColorMode.HS}},
    )
    assert c.supports_color_temp
    assert c.supports_color
    assert c.supports_brightness


def test_brightness_only_light_no_color_temp() -> None:
    c = caps(modes=[CM_BRIGHTNESS])
    assert c.supports_brightness
    assert not c.supports_color_temp
    assert not c.supports_color


def test_white_mode_implies_brightness() -> None:
    from custom_components.adaptive_lighting_redux.capability_checker import CM_WHITE

    c = caps(modes=[CM_WHITE])
    assert c.supports_brightness
    assert not c.supports_color_temp
    assert not c.supports_color


def test_min_max_kelvin_captured_from_attributes() -> None:
    c = LightCapabilities.from_state_attributes(
        "light.test",
        {"supported_color_modes": [CM_COLOR_TEMP], "min_color_temp_kelvin": 2200, "max_color_temp_kelvin": 4000},
    )
    assert c.min_color_temp_kelvin == 2200
    assert c.max_color_temp_kelvin == 4000


def test_min_max_kelvin_missing_yields_none() -> None:
    c = caps(modes=[CM_COLOR_TEMP])
    assert c.min_color_temp_kelvin is None
    assert c.max_color_temp_kelvin is None


def test_min_max_kelvin_zero_or_negative_yields_none() -> None:
    c = LightCapabilities.from_state_attributes(
        "light.test",
        {"supported_color_modes": [CM_COLOR_TEMP], "min_color_temp_kelvin": 0, "max_color_temp_kelvin": -1},
    )
    assert c.min_color_temp_kelvin is None
    assert c.max_color_temp_kelvin is None


def test_min_max_kelvin_float_coerced_to_int() -> None:
    c = LightCapabilities.from_state_attributes(
        "light.test",
        {"supported_color_modes": [CM_COLOR_TEMP], "min_color_temp_kelvin": 2200.5, "max_color_temp_kelvin": 4000.9},
    )
    assert c.min_color_temp_kelvin == 2200
    assert c.max_color_temp_kelvin == 4000


def test_min_max_kelvin_garbage_yields_none() -> None:
    c = LightCapabilities.from_state_attributes(
        "light.test",
        {"supported_color_modes": [CM_COLOR_TEMP], "min_color_temp_kelvin": "warm", "max_color_temp_kelvin": True},
    )
    assert c.min_color_temp_kelvin is None
    assert c.max_color_temp_kelvin is None
