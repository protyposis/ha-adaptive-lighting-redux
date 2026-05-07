# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingTypeArgument=false, reportUntypedFunctionDecorator=false, reportUnusedCallResult=false
from __future__ import annotations

from types import SimpleNamespace

import pytest

from custom_components.adaptive_lighting_redux.capability_checker import LightCapabilities
from custom_components.adaptive_lighting_redux.const import WorkaroundType
from custom_components.adaptive_lighting_redux.diagnostics import async_get_config_entry_diagnostics
from custom_components.adaptive_lighting_redux.managed_light import LightOverrides, ManagedLight
from custom_components.adaptive_lighting_redux.manual_control import ManualState
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues


def _make_light(
    entity_id: str,
    *,
    is_on: bool = False,
    sleep_mode: bool = False,
    workaround: WorkaroundType = WorkaroundType.NONE,
    caps: LightCapabilities | None = None,
    brightness_manual: bool = False,
    color_manual: bool = False,
) -> ManagedLight:
    light = ManagedLight(entity_id=entity_id, overrides=LightOverrides(), workaround=workaround)
    light.is_on = is_on
    light.sleep_mode = sleep_mode
    light._capabilities = caps
    light._manual = ManualState(brightness_manual=brightness_manual, color_manual=color_manual)
    return light


def _make_entry(entry_id: str, title: str, options: dict, lights: dict) -> SimpleNamespace:
    class FakeLightController:
        def get_workaround_type(self, _entity_id: str) -> WorkaroundType:
            return WorkaroundType.NONE

    class FakeController:
        def __init__(self) -> None:
            self.managed_entity_ids = list(lights.keys())
            self._lights = lights
            self.light_controller = FakeLightController()

        def get_light(self, entity_id: str) -> ManagedLight | None:
            return self._lights.get(entity_id)

        async def _async_get_solar_events(self):
            return None

        async def async_get_current_sun_elevation_deg(self) -> float:
            return 42.0

        async def async_get_current_adaptive_values(self, _entity_id: str) -> AdaptiveValues:
            return AdaptiveValues(brightness_pct=80, color_temp_kelvin=4000, sun_position=0.5)

    entry = SimpleNamespace(
        entry_id=entry_id,
        title=title,
        options=options,
        data={},
        subentries={},
        runtime_data=FakeController(),
    )
    return entry


@pytest.mark.asyncio
async def test_diagnostics_returns_entry_metadata() -> None:
    entry = _make_entry("entry-1", "Living Room", {"interval": 90}, {})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    assert result["entry_id"] == "entry-1"
    assert result["title"] == "Living Room"
    assert result["options"] == {"interval": 90}
    assert result["lights"] == {}


@pytest.mark.asyncio
async def test_diagnostics_light_with_no_capabilities() -> None:
    light = _make_light("light.kitchen", is_on=True)
    entry = _make_entry("e1", "T", {}, {"light.kitchen": light})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    info = result["lights"]["light.kitchen"]
    assert info["is_on"] is True
    assert info["sleep_mode"] is False
    assert info["workaround"] == WorkaroundType.NONE.value
    assert info["capabilities"] is None
    assert info["manual"]["brightness_manual"] is False
    assert info["manual"]["color_manual"] is False
    assert info["adaptive_brightness_pct"] == 80
    assert info["adaptive_color_temp_kelvin"] == 4000
    assert result["sun_elevation_deg"] == 42.0


@pytest.mark.asyncio
async def test_diagnostics_light_with_capabilities() -> None:
    from custom_components.adaptive_lighting_redux.capability_checker import CM_BRIGHTNESS, CM_COLOR_TEMP

    caps = LightCapabilities(entity_id="light.bedroom", supported_color_modes=frozenset({CM_BRIGHTNESS, CM_COLOR_TEMP}))
    light = _make_light("light.bedroom", is_on=False, caps=caps, brightness_manual=True)
    entry = _make_entry("e1", "T", {}, {"light.bedroom": light})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    info = result["lights"]["light.bedroom"]
    assert info["capabilities"] is not None
    assert info["capabilities"]["supports_brightness"] is True
    assert info["capabilities"]["supports_color_temp"] is True
    assert info["capabilities"]["is_onoff_only"] is False
    assert info["manual"]["brightness_manual"] is True


@pytest.mark.asyncio
async def test_diagnostics_unmanaged_light_marked_not_managed() -> None:
    class FakeController:
        managed_entity_ids = ["light.ghost"]
        light_controller = SimpleNamespace(get_workaround_type=lambda _eid: WorkaroundType.NONE)

        def get_light(self, entity_id: str) -> None:
            return None

        async def _async_get_solar_events(self):
            return None

        async def async_get_current_sun_elevation_deg(self) -> float:
            return 0.0

        async def async_get_current_adaptive_values(self, _entity_id: str) -> None:
            return None

    entry = SimpleNamespace(
        entry_id="e1",
        title="T",
        options={},
        data={},
        subentries={},
        runtime_data=FakeController(),
    )
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]
    assert result["lights"]["light.ghost"] == {"managed": False}


@pytest.mark.asyncio
async def test_diagnostics_sleep_mode_and_workaround() -> None:
    light = _make_light(
        "light.hall",
        sleep_mode=True,
        workaround=WorkaroundType.TRADFRI,
        color_manual=True,
    )
    entry = _make_entry("e1", "T", {}, {"light.hall": light})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    info = result["lights"]["light.hall"]
    assert info["sleep_mode"] is True
    assert info["workaround"] == WorkaroundType.TRADFRI.value
    assert info["manual"]["color_manual"] is True


@pytest.mark.asyncio
async def test_diagnostics_simulated_entry_returns_marker() -> None:
    devices = [{"name": "Demo", "unique_id": "demo", "color_modes": ["brightness"]}]
    entry = SimpleNamespace(
        entry_id="sim-1",
        title="Simulated Lights",
        options={},
        data={"entry_type": "simulated_lights", "simulated_devices": devices},
    )
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]
    assert result["entry_type"] == "simulated_lights"
    assert result["simulated_devices"] == devices
    assert "lights" not in result


@pytest.mark.asyncio
async def test_diagnostics_missing_runtime_data_returns_error_marker() -> None:
    entry = SimpleNamespace(
        entry_id="broken-1",
        title="Broken",
        options={"interval": 90},
        data={},
        subentries={},
    )
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]
    assert result["error"] == "controller_not_initialized"
    assert result["options"] == {"interval": 90}
    assert "lights" not in result


@pytest.mark.asyncio
async def test_diagnostics_includes_entry_data_and_subentries() -> None:
    subentry = SimpleNamespace(
        subentry_type="light",
        title="Kitchen",
        data={"light_entity_id": "light.kitchen", "workaround": "auto", "override_min_brightness": 5},
    )
    entry = SimpleNamespace(
        entry_id="e1",
        title="T",
        options={"interval": 90},
        data={"name": "Living Room"},
        subentries={"sub-1": subentry},
        runtime_data=None,
    )
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]
    assert result["data"] == {"name": "Living Room"}
    assert result["subentries"]["sub-1"] == {
        "subentry_type": "light",
        "title": "Kitchen",
        "data": {"light_entity_id": "light.kitchen", "workaround": "auto", "override_min_brightness": 5},
    }
