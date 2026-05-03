"""Unit tests for light group expansion helpers."""

# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingTypeArgument=false, reportUntypedFunctionDecorator=false, reportUnusedCallResult=false, reportCallIssue=false, reportMissingParameterType=false, reportArgumentType=false
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import homeassistant.helpers.entity_registry as er_mod
import pytest
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import State
from homeassistant.helpers.target import SelectedEntities, TargetSelection

import custom_components.adaptive_lighting_redux.group_expansion as group_expansion


def make_hass(states: dict[str, State] | None = None) -> SimpleNamespace:
    state_lookup = states or {}
    return SimpleNamespace(
        data={},
        states=SimpleNamespace(get=MagicMock(side_effect=lambda entity_id: state_lookup.get(entity_id))),
    )


def make_registry(entries: dict[str, SimpleNamespace | None]) -> SimpleNamespace:
    return SimpleNamespace(async_get=MagicMock(side_effect=lambda entity_id: entries.get(entity_id)))


def make_state(entity_id: str, members: list[str]) -> State:
    return State(entity_id, "on", {ATTR_ENTITY_ID: members})


def test_is_light_group_returns_true_for_group_platform_light(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    registry = make_registry({"light.group_x": SimpleNamespace(domain="light", platform="group")})
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    assert group_expansion.is_light_group(hass, "light.group_x")


def test_is_light_group_returns_false_for_regular_light(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    registry = make_registry({"light.kitchen": SimpleNamespace(domain="light", platform="mqtt")})
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    assert not group_expansion.is_light_group(hass, "light.kitchen")


def test_is_light_group_returns_false_for_unknown_entity(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    registry = make_registry({})
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    assert not group_expansion.is_light_group(hass, "light.unknown")


def test_expand_light_groups_passes_through_non_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    registry = make_registry(
        {
            "light.a": SimpleNamespace(domain="light", platform="mqtt"),
            "switch.b": None,
        }
    )
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    assert group_expansion.expand_light_groups(hass, ["light.a", "switch.b"]) == ["light.a", "switch.b"]


def test_expand_light_groups_flattens_one_level(monkeypatch: pytest.MonkeyPatch) -> None:
    states = {"light.group_x": make_state("light.group_x", ["light.a", "light.b"])}
    hass = make_hass(states)
    registry = make_registry(
        {
            "light.group_x": SimpleNamespace(domain="light", platform="group"),
            "light.a": SimpleNamespace(domain="light", platform="mqtt"),
            "light.b": SimpleNamespace(domain="light", platform="mqtt"),
        }
    )
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    assert group_expansion.expand_light_groups(hass, ["light.group_x"]) == ["light.a", "light.b"]


def test_expand_light_groups_recurses_through_nested_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    states = {
        "light.group_x": make_state("light.group_x", ["light.group_y", "light.a"]),
        "light.group_y": make_state("light.group_y", ["light.b"]),
    }
    hass = make_hass(states)
    registry = make_registry(
        {
            "light.group_x": SimpleNamespace(domain="light", platform="group"),
            "light.group_y": SimpleNamespace(domain="light", platform="group"),
            "light.a": SimpleNamespace(domain="light", platform="mqtt"),
            "light.b": SimpleNamespace(domain="light", platform="mqtt"),
        }
    )
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    assert group_expansion.expand_light_groups(hass, ["light.group_x"]) == ["light.a", "light.b"]


def test_expand_light_groups_dedupes_overlapping_membership(monkeypatch: pytest.MonkeyPatch) -> None:
    states = {
        "light.group_x": make_state("light.group_x", ["light.a", "light.group_y"]),
        "light.group_y": make_state("light.group_y", ["light.a", "light.b"]),
    }
    hass = make_hass(states)
    registry = make_registry(
        {
            "light.group_x": SimpleNamespace(domain="light", platform="group"),
            "light.group_y": SimpleNamespace(domain="light", platform="group"),
            "light.a": SimpleNamespace(domain="light", platform="mqtt"),
            "light.b": SimpleNamespace(domain="light", platform="mqtt"),
        }
    )
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    assert group_expansion.expand_light_groups(hass, ["light.group_x"]) == ["light.a", "light.b"]


def test_expand_light_groups_breaks_cycles_without_recursion_error(monkeypatch: pytest.MonkeyPatch) -> None:
    states = {
        "light.g1": make_state("light.g1", ["light.g2"]),
        "light.g2": make_state("light.g2", ["light.g1"]),
    }
    hass = make_hass(states)
    registry = make_registry(
        {
            "light.g1": SimpleNamespace(domain="light", platform="group"),
            "light.g2": SimpleNamespace(domain="light", platform="group"),
        }
    )
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    assert group_expansion.expand_light_groups(hass, ["light.g1"]) == []


def test_expand_light_groups_handles_missing_state(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    registry = make_registry({"light.group_x": SimpleNamespace(domain="light", platform="group")})
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    assert group_expansion.expand_light_groups(hass, ["light.group_x"]) == []


def test_extract_target_entity_ids_resolves_area_selector(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    captured: dict[str, TargetSelection | bool] = {}
    registry = make_registry({"light.area_light": SimpleNamespace(domain="light", platform="mqtt")})
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    def fake_extract(_hass_obj: object, selection: object, expand_group: bool) -> SelectedEntities:
        captured["selection"] = selection
        captured["expand_group"] = expand_group
        return SelectedEntities(indirectly_referenced={"light.area_light", "switch.ignored"})

    monkeypatch.setattr(group_expansion, "async_extract_referenced_entity_ids", fake_extract)

    assert group_expansion.extract_target_entity_ids(hass, {"area_id": "living_room"}) == ["light.area_light"]
    assert captured["expand_group"] is True
    selection = captured["selection"]
    assert isinstance(selection, TargetSelection)
    assert selection.area_ids == {"living_room"}


def test_extract_target_entity_ids_combines_with_recursive_group_expansion(monkeypatch: pytest.MonkeyPatch) -> None:
    states = {
        "light.group_x": make_state("light.group_x", ["light.a", "light.group_y"]),
        "light.group_y": make_state("light.group_y", ["light.b"]),
    }
    hass = make_hass(states)
    registry = make_registry(
        {
            "light.group_x": SimpleNamespace(domain="light", platform="group"),
            "light.group_y": SimpleNamespace(domain="light", platform="group"),
            "light.a": SimpleNamespace(domain="light", platform="mqtt"),
            "light.b": SimpleNamespace(domain="light", platform="mqtt"),
        }
    )
    monkeypatch.setattr(er_mod, "async_get", MagicMock(return_value=registry))

    def fake_extract(hass_obj: object, selection: object, expand_group: bool) -> SelectedEntities:
        _ = hass_obj
        _ = selection
        assert expand_group is True
        return SelectedEntities(referenced={"light.group_x"})

    monkeypatch.setattr(group_expansion, "async_extract_referenced_entity_ids", fake_extract)

    assert group_expansion.extract_target_entity_ids(hass, {"entity_id": ["light.group_x"]}) == ["light.a", "light.b"]
