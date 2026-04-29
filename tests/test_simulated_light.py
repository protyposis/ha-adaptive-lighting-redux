# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingParameterType=false, reportMissingTypeArgument=false, reportAttributeAccessIssue=false, reportUnknownLambdaType=false, reportUntypedFunctionDecorator=false, reportAssignmentType=false
from __future__ import annotations

import pytest
from adaptive_lighting_redux.const import DOMAIN
from adaptive_lighting_redux.simulated_light import (
    DEFAULT_DEVICES,
    SimulatedLightDevice,
    _primary_mode,
)

try:
    from homeassistant.components.light.const import ColorMode, LightEntityFeature
except ImportError:
    pytest.skip("homeassistant not available", allow_module_level=True)


def make_ct_light() -> SimulatedLightDevice:
    return SimulatedLightDevice(
        name="Test CT",
        unique_id="test_ct",
        color_modes=[ColorMode.COLOR_TEMP],
        min_color_temp_kelvin=2700,
        max_color_temp_kelvin=6500,
    )


def make_brightness_light() -> SimulatedLightDevice:
    return SimulatedLightDevice(
        name="Test Brightness",
        unique_id="test_brightness",
        color_modes=[ColorMode.BRIGHTNESS],
    )


def make_rgbw_light() -> SimulatedLightDevice:
    return SimulatedLightDevice(
        name="Test RGBW",
        unique_id="test_rgbw",
        color_modes=[ColorMode.RGBW],
    )


def test_initial_state_is_off() -> None:
    light = make_ct_light()
    assert light.is_on is False
    assert light.brightness is None
    assert light.color_temp_kelvin is None


def test_supported_color_modes_ct() -> None:
    light = make_ct_light()
    assert light.supported_color_modes == frozenset({ColorMode.COLOR_TEMP})


def test_supported_color_modes_brightness() -> None:
    light = make_brightness_light()
    assert light.supported_color_modes == frozenset({ColorMode.BRIGHTNESS})


def test_supported_color_modes_rgbw() -> None:
    light = make_rgbw_light()
    assert light.supported_color_modes == frozenset({ColorMode.RGBW})


def test_color_mode_ct_primary() -> None:
    light = make_ct_light()
    assert light.color_mode == ColorMode.COLOR_TEMP


def test_color_mode_brightness_primary() -> None:
    light = make_brightness_light()
    assert light.color_mode == ColorMode.BRIGHTNESS


@pytest.mark.asyncio
async def test_turn_on_sets_is_on() -> None:
    light = make_ct_light()
    await light.async_turn_on()
    assert light.is_on is True


@pytest.mark.asyncio
async def test_turn_off_clears_is_on() -> None:
    light = make_ct_light()
    await light.async_turn_on()
    await light.async_turn_off()
    assert light.is_on is False


@pytest.mark.asyncio
async def test_turn_on_with_brightness() -> None:
    light = make_brightness_light()
    await light.async_turn_on(brightness=128)
    assert light.brightness == 128


@pytest.mark.asyncio
async def test_turn_on_applies_color_temp_kelvin() -> None:
    light = make_ct_light()
    await light.async_turn_on(color_temp_kelvin=3000, brightness=200)
    assert light.color_temp_kelvin == 3000
    assert light.brightness == 200


@pytest.mark.asyncio
async def test_turn_on_ignores_color_temp_for_brightness_only_light() -> None:
    light = make_brightness_light()
    await light.async_turn_on(color_temp_kelvin=3000, brightness=100)
    assert light.color_temp_kelvin is None
    assert light.brightness == 100


@pytest.mark.asyncio
async def test_turn_on_applies_rgbw() -> None:
    light = make_rgbw_light()
    await light.async_turn_on(rgbw_color=(255, 0, 0, 128))
    assert light.rgbw_color == (255, 0, 0, 128)


@pytest.mark.asyncio
async def test_turn_on_ignores_rgbw_for_ct_light() -> None:
    light = make_ct_light()
    await light.async_turn_on(rgbw_color=(255, 0, 0, 128))
    assert light.rgbw_color is None


@pytest.mark.asyncio
async def test_toggle_turns_on_when_off() -> None:
    light = make_ct_light()
    await light.async_toggle()
    assert light.is_on is True


@pytest.mark.asyncio
async def test_toggle_turns_off_when_on() -> None:
    light = make_ct_light()
    await light.async_turn_on()
    await light.async_toggle()
    assert light.is_on is False


@pytest.mark.asyncio
async def test_turn_on_twice_updates_brightness() -> None:
    light = make_brightness_light()
    await light.async_turn_on(brightness=50)
    await light.async_turn_on(brightness=200)
    assert light.brightness == 200
    assert light.is_on is True


@pytest.mark.asyncio
async def test_turn_on_without_kwargs_does_not_clear_previous_state() -> None:
    light = make_ct_light()
    await light.async_turn_on(brightness=100, color_temp_kelvin=4000)
    await light.async_turn_on()
    assert light.brightness == 100
    assert light.color_temp_kelvin == 4000


def test_from_config_ct() -> None:
    cfg = {
        "name": "My CT",
        "unique_id": "my_ct",
        "color_modes": [ColorMode.COLOR_TEMP.value],
        "min_color_temp_kelvin": 2700,
        "max_color_temp_kelvin": 6500,
    }
    light = SimulatedLightDevice.from_config(cfg)
    assert light.name == "My CT"
    assert light.unique_id == "my_ct"
    assert ColorMode.COLOR_TEMP in (light.supported_color_modes or set())
    assert light.min_color_temp_kelvin == 2700
    assert light.max_color_temp_kelvin == 6500


def test_from_config_brightness_only() -> None:
    cfg = {
        "name": "Dimmable",
        "unique_id": "dimmable",
        "color_modes": [ColorMode.BRIGHTNESS.value],
    }
    light = SimulatedLightDevice.from_config(cfg)
    assert ColorMode.COLOR_TEMP not in (light.supported_color_modes or set())


def test_primary_mode_prefers_color_temp_over_brightness() -> None:
    result = _primary_mode([ColorMode.BRIGHTNESS, ColorMode.COLOR_TEMP])
    assert result == ColorMode.COLOR_TEMP


def test_primary_mode_prefers_rgbww_over_rgbw() -> None:
    result = _primary_mode([ColorMode.RGBW, ColorMode.RGBWW])
    assert result == ColorMode.RGBWW


def test_primary_mode_single() -> None:
    assert _primary_mode([ColorMode.BRIGHTNESS]) == ColorMode.BRIGHTNESS


def test_primary_mode_empty_returns_unknown() -> None:
    assert _primary_mode([]) == ColorMode.UNKNOWN


def test_default_devices_have_required_keys() -> None:
    for device in DEFAULT_DEVICES:
        assert "name" in device
        assert "unique_id" in device
        assert "color_modes" in device
        assert len(device["color_modes"]) > 0


def test_default_devices_unique_ids_are_unique() -> None:
    ids = [d["unique_id"] for d in DEFAULT_DEVICES]
    assert len(ids) == len(set(ids))


def test_default_devices_all_instantiable() -> None:
    for cfg in DEFAULT_DEVICES:
        light = SimulatedLightDevice.from_config(cfg)
        assert light.name == cfg["name"]


def test_supported_features_includes_transition() -> None:
    light = make_ct_light()
    assert light.supported_features is not None
    assert light.supported_features & LightEntityFeature.TRANSITION


def test_device_info_uses_domain_and_unique_id() -> None:
    light = make_ct_light()
    assert light.device_info is not None
    assert (DOMAIN, "test_ct") in light.device_info["identifiers"]
    assert light.device_info["manufacturer"] == "Adaptive Lighting Redux"
    assert light.device_info["model"] == "Simulated Light (for testing) Color Temperature"


def test_device_info_model_brightness_only() -> None:
    light = make_brightness_light()
    assert light.device_info is not None
    assert light.device_info["model"] == "Simulated Light (for testing) Brightness"


def test_device_info_model_rgbw() -> None:
    light = make_rgbw_light()
    assert light.device_info is not None
    assert light.device_info["model"] == "Simulated Light (for testing) RGBW"
