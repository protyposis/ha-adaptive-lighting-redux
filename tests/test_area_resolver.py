"""Unit tests for area_resolver — uses fake registries for HA isolation where possible."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import pytest
from homeassistant.core import HomeAssistant

from custom_components.adaptive_lighting_redux import area_resolver as ar
from custom_components.adaptive_lighting_redux.area_resolver import (
    RoomClampCalculator,
    compute_room_kelvin_intersection,
)
from custom_components.adaptive_lighting_redux.capability_checker import CM_COLOR_TEMP, LightCapabilities


def _ct_caps(entity_id: str, lo: int | None, hi: int | None) -> LightCapabilities:
    return LightCapabilities(
        entity_id=entity_id,
        supported_color_modes=frozenset({CM_COLOR_TEMP}),
        min_color_temp_kelvin=lo,
        max_color_temp_kelvin=hi,
    )


def test_intersection_two_ranges() -> None:
    result = compute_room_kelvin_intersection([_ct_caps("light.a", 2000, 4000), _ct_caps("light.b", 2000, 6000)])
    assert result == (2000, 4000)


def test_intersection_three_ranges() -> None:
    result = compute_room_kelvin_intersection(
        [
            _ct_caps("light.a", 2200, 6500),
            _ct_caps("light.b", 2700, 5500),
            _ct_caps("light.c", 2500, 6000),
        ]
    )
    assert result == (2700, 5500)


def test_intersection_empty_when_no_overlap() -> None:
    result = compute_room_kelvin_intersection([_ct_caps("light.a", 2000, 3000), _ct_caps("light.b", 4000, 6000)])
    assert result is None


def test_intersection_ignores_lights_without_kelvin_data() -> None:
    result = compute_room_kelvin_intersection([_ct_caps("light.a", None, None), _ct_caps("light.b", 2700, 5500)])
    assert result == (2700, 5500)


def test_intersection_returns_none_when_all_lights_lack_data() -> None:
    result = compute_room_kelvin_intersection([_ct_caps("light.a", None, None)])
    assert result is None


def test_intersection_swapped_bounds_normalized() -> None:
    result = compute_room_kelvin_intersection([_ct_caps("light.a", 6000, 2000)])
    assert result == (2000, 6000)


def test_intersection_single_light_returns_its_range() -> None:
    result = compute_room_kelvin_intersection([_ct_caps("light.a", 2700, 4000)])
    assert result == (2700, 4000)


@dataclass
class _FakeRegEntry:
    area_id: str | None = None
    device_id: str | None = None


@dataclass
class _FakeDevice:
    area_id: str | None = None


class _FakeEntityRegistry:
    def __init__(self, entries: dict[str, _FakeRegEntry]) -> None:
        self._entries = entries

    def async_get(self, entity_id: str) -> _FakeRegEntry | None:
        return self._entries.get(entity_id)


class _FakeDeviceRegistry:
    def __init__(self, devices: dict[str, _FakeDevice]) -> None:
        self._devices = devices

    def async_get(self, device_id: str) -> _FakeDevice | None:
        return self._devices.get(device_id)


class _FakeHass:
    def __init__(self, ent_reg: _FakeEntityRegistry, dev_reg: _FakeDeviceRegistry) -> None:
        self._ent = ent_reg
        self._dev = dev_reg


def _patched_calc(
    monkeypatch: pytest.MonkeyPatch, ent_reg: _FakeEntityRegistry, dev_reg: _FakeDeviceRegistry
) -> tuple[RoomClampCalculator, HomeAssistant]:
    monkeypatch.setattr(ar.er, "async_get", lambda _hass: ent_reg)
    monkeypatch.setattr(ar.dr, "async_get", lambda _hass: dev_reg)
    return RoomClampCalculator(), cast(HomeAssistant, _FakeHass(ent_reg, dev_reg))


def test_clamp_returns_none_when_only_one_ct_light_in_room(monkeypatch) -> None:
    ent_reg = _FakeEntityRegistry(
        {
            "light.a": _FakeRegEntry(area_id="kitchen"),
            "light.b": _FakeRegEntry(area_id="kitchen"),
        }
    )
    dev_reg = _FakeDeviceRegistry({})
    calc, hass = _patched_calc(monkeypatch, ent_reg, dev_reg)

    caps = {
        "light.a": _ct_caps("light.a", 2700, 4000),
        "light.b": LightCapabilities(entity_id="light.b", supported_color_modes=frozenset({"brightness"})),
    }
    assert calc.clamp_for_light(hass, "light.a", ["light.a", "light.b"], caps) is None


def test_clamp_intersects_two_ct_lights_in_same_room(monkeypatch) -> None:
    ent_reg = _FakeEntityRegistry(
        {
            "light.a": _FakeRegEntry(area_id="kitchen"),
            "light.b": _FakeRegEntry(area_id="kitchen"),
        }
    )
    dev_reg = _FakeDeviceRegistry({})
    calc, hass = _patched_calc(monkeypatch, ent_reg, dev_reg)

    caps = {
        "light.a": _ct_caps("light.a", 2000, 4000),
        "light.b": _ct_caps("light.b", 2000, 6000),
    }
    assert calc.clamp_for_light(hass, "light.a", ["light.a", "light.b"], caps) == (2000, 4000)


def test_clamp_uses_device_area_fallback(monkeypatch) -> None:
    ent_reg = _FakeEntityRegistry(
        {
            "light.a": _FakeRegEntry(area_id=None, device_id="dev1"),
            "light.b": _FakeRegEntry(area_id="kitchen"),
        }
    )
    dev_reg = _FakeDeviceRegistry({"dev1": _FakeDevice(area_id="kitchen")})
    calc, hass = _patched_calc(monkeypatch, ent_reg, dev_reg)

    caps = {
        "light.a": _ct_caps("light.a", 2000, 4000),
        "light.b": _ct_caps("light.b", 2000, 6000),
    }
    assert calc.clamp_for_light(hass, "light.a", ["light.a", "light.b"], caps) == (2000, 4000)


def test_clamp_excludes_lights_in_other_rooms(monkeypatch) -> None:
    ent_reg = _FakeEntityRegistry(
        {
            "light.a": _FakeRegEntry(area_id="kitchen"),
            "light.b": _FakeRegEntry(area_id="kitchen"),
            "light.c": _FakeRegEntry(area_id="office"),
        }
    )
    dev_reg = _FakeDeviceRegistry({})
    calc, hass = _patched_calc(monkeypatch, ent_reg, dev_reg)

    caps = {
        "light.a": _ct_caps("light.a", 2000, 4000),
        "light.b": _ct_caps("light.b", 2000, 6000),
        "light.c": _ct_caps("light.c", 2000, 2500),
    }
    assert calc.clamp_for_light(hass, "light.a", ["light.a", "light.b", "light.c"], caps) == (2000, 4000)


def test_clamp_returns_none_for_unknown_room(monkeypatch) -> None:
    ent_reg = _FakeEntityRegistry({"light.a": _FakeRegEntry(area_id=None, device_id=None)})
    dev_reg = _FakeDeviceRegistry({})
    calc, hass = _patched_calc(monkeypatch, ent_reg, dev_reg)
    assert calc.clamp_for_light(hass, "light.a", ["light.a"], {}) is None


def test_clamp_returns_none_when_intersection_empty_and_warns_once(monkeypatch, caplog) -> None:
    ent_reg = _FakeEntityRegistry(
        {
            "light.a": _FakeRegEntry(area_id="kitchen"),
            "light.b": _FakeRegEntry(area_id="kitchen"),
        }
    )
    dev_reg = _FakeDeviceRegistry({})
    calc, hass = _patched_calc(monkeypatch, ent_reg, dev_reg)

    caps = {
        "light.a": _ct_caps("light.a", 2000, 3000),
        "light.b": _ct_caps("light.b", 4000, 6000),
    }
    with caplog.at_level("WARNING", logger="custom_components.adaptive_lighting_redux.area_resolver"):
        assert calc.clamp_for_light(hass, "light.a", ["light.a", "light.b"], caps) is None
        assert calc.clamp_for_light(hass, "light.b", ["light.a", "light.b"], caps) is None
    warnings = [r for r in caplog.records if "no overlapping color-temperature range" in r.message]
    assert len(warnings) == 1


def test_invalidate_clears_cache(monkeypatch) -> None:
    ent_reg = _FakeEntityRegistry(
        {
            "light.a": _FakeRegEntry(area_id="kitchen"),
            "light.b": _FakeRegEntry(area_id="kitchen"),
        }
    )
    dev_reg = _FakeDeviceRegistry({})
    calc, hass = _patched_calc(monkeypatch, ent_reg, dev_reg)
    caps = {
        "light.a": _ct_caps("light.a", 2000, 4000),
        "light.b": _ct_caps("light.b", 2000, 6000),
    }
    assert calc.clamp_for_light(hass, "light.a", ["light.a", "light.b"], caps) == (2000, 4000)
    calc.invalidate()
    assert calc._room_clamp == {}
    assert calc._light_room == {}
