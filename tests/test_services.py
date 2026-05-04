"""Unit tests for Adaptive Lighting services."""

# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingTypeArgument=false, reportUntypedFunctionDecorator=false, reportUnusedCallResult=false, reportCallIssue=false, reportMissingParameterType=false, reportArgumentType=false
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.adaptive_lighting_redux import services as services_module
from custom_components.adaptive_lighting_redux.const import (
    DOMAIN,
    SERVICE_APPLY,
    SERVICE_SET_MANUAL_CONTROL,
)
from custom_components.adaptive_lighting_redux.services import (
    _async_remove_coordinator,
    _get_coordinators,
    _group_entity_ids,
    async_add_coordinator,
    async_register_services,
    async_unload_services,
)


class FakeServiceRegistry:
    """Minimal service registry for unit tests."""

    def __init__(self) -> None:
        self._handlers: dict[tuple[str, str], object] = {}

    def has_service(self, domain: str, service: str) -> bool:
        return (domain, service) in self._handlers

    def async_register(self, domain: str, service: str, handler, schema=None) -> None:
        _ = schema
        self._handlers[(domain, service)] = handler

    def async_remove(self, domain: str, service: str) -> None:
        self._handlers.pop((domain, service), None)

    async def async_call(self, domain: str, service: str, data: dict | None = None) -> None:
        await self._handlers[(domain, service)](SimpleNamespace(data=data or {}))


def make_hass() -> SimpleNamespace:
    """Create a minimal hass stub."""
    return SimpleNamespace(data={}, services=FakeServiceRegistry())


def make_coordinator(entry_id: str, entity_ids: list[str]) -> SimpleNamespace:
    """Create a coordinator stub."""
    return SimpleNamespace(
        entry_id=entry_id,
        managed_entity_ids=entity_ids,
        async_refresh=AsyncMock(),
        async_set_manual_control=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_apply_calls_coordinator_refresh() -> None:
    hass = make_hass()
    coordinator = make_coordinator("entry-1", ["light.one"])

    await async_register_services(hass)
    async_add_coordinator(hass, coordinator)
    await hass.services.async_call(DOMAIN, SERVICE_APPLY)

    coordinator.async_refresh.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_set_manual_control_delegates_to_coordinator(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    coordinator = make_coordinator("entry-1", ["light.one"])

    await async_register_services(hass)
    async_add_coordinator(hass, coordinator)
    hass.data[DOMAIN]["light_owners"] = {"light.one": "entry-1"}
    monkeypatch.setattr(services_module, "expand_light_groups", lambda _hass, entity_ids: list(entity_ids))
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {"entity_id": ["light.one"], "manual_control": True},
    )

    coordinator.async_set_manual_control.assert_awaited_once_with(["light.one"], True)


@pytest.mark.asyncio
async def test_multiple_coordinators_apply_to_correct_lights(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    coordinator_one = make_coordinator("entry-1", ["light.one", "light.shared"])
    coordinator_two = make_coordinator("entry-2", ["light.two"])

    await async_register_services(hass)
    async_add_coordinator(hass, coordinator_one)
    async_add_coordinator(hass, coordinator_two)
    hass.data[DOMAIN]["light_owners"] = {"light.one": "entry-1", "light.two": "entry-2"}
    monkeypatch.setattr(services_module, "expand_light_groups", lambda _hass, entity_ids: list(entity_ids))
    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {"entity_id": ["light.one", "light.two"]},
    )

    coordinator_one.async_refresh.assert_awaited_once_with(["light.one"])
    coordinator_two.async_refresh.assert_awaited_once_with(["light.two"])


@pytest.mark.asyncio
async def test_apply_expands_light_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    coordinator = make_coordinator("entry-1", ["light.a", "light.b"])

    await async_register_services(hass)
    async_add_coordinator(hass, coordinator)
    hass.data[DOMAIN]["light_owners"] = {"light.a": "entry-1", "light.b": "entry-1"}
    monkeypatch.setattr(
        services_module,
        "expand_light_groups",
        lambda _hass, entity_ids: ["light.a", "light.b"],
    )

    await hass.services.async_call(DOMAIN, SERVICE_APPLY, {"entity_id": ["light.group"]})

    coordinator.async_refresh.assert_awaited_once_with(["light.a", "light.b"])


@pytest.mark.asyncio
async def test_set_manual_control_expands_light_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    coordinator = make_coordinator("entry-1", ["light.a", "light.b"])

    await async_register_services(hass)
    async_add_coordinator(hass, coordinator)
    hass.data[DOMAIN]["light_owners"] = {"light.a": "entry-1", "light.b": "entry-1"}
    monkeypatch.setattr(
        services_module,
        "expand_light_groups",
        lambda _hass, entity_ids: ["light.a", "light.b"],
    )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {"entity_id": ["light.group"], "manual_control": True},
    )

    coordinator.async_set_manual_control.assert_awaited_once_with(["light.a", "light.b"], True)


@pytest.mark.asyncio
async def test_apply_routes_to_owning_controller(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    coordinator_one = make_coordinator("entry-1", ["light.a"])
    coordinator_two = make_coordinator("entry-2", ["light.b"])

    await async_register_services(hass)
    async_add_coordinator(hass, coordinator_one)
    async_add_coordinator(hass, coordinator_two)
    hass.data[DOMAIN]["light_owners"] = {"light.a": "entry-1", "light.b": "entry-2"}
    monkeypatch.setattr(
        services_module,
        "expand_light_groups",
        lambda _hass, entity_ids: ["light.a", "light.b"],
    )

    await hass.services.async_call(DOMAIN, SERVICE_APPLY, {"entity_id": ["light.group"]})

    coordinator_one.async_refresh.assert_awaited_once_with(["light.a"])
    coordinator_two.async_refresh.assert_awaited_once_with(["light.b"])


@pytest.mark.asyncio
async def test_apply_ignores_unmanaged_leaves_after_expansion(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    coordinator = make_coordinator("entry-1", ["light.a"])

    await async_register_services(hass)
    async_add_coordinator(hass, coordinator)
    hass.data[DOMAIN]["light_owners"] = {"light.a": "entry-1"}
    monkeypatch.setattr(
        services_module,
        "expand_light_groups",
        lambda _hass, entity_ids: ["light.a", "light.unmanaged"],
    )

    await hass.services.async_call(DOMAIN, SERVICE_APPLY, {"entity_id": ["light.group"]})

    coordinator.async_refresh.assert_awaited_once_with(["light.a"])


def test_async_remove_coordinator_returns_false_when_others_remain() -> None:
    hass = make_hass()
    c1 = make_coordinator("entry-1", [])
    c2 = make_coordinator("entry-2", [])
    async_add_coordinator(hass, c1)
    async_add_coordinator(hass, c2)

    still_has_more = not _async_remove_coordinator(hass, c1)
    assert still_has_more is True


def test_async_remove_coordinator_returns_true_when_last_removed() -> None:
    hass = make_hass()
    c1 = make_coordinator("entry-1", [])
    async_add_coordinator(hass, c1)

    empty = _async_remove_coordinator(hass, c1)
    assert empty is True


def test_async_remove_coordinator_noop_for_unknown_coordinator() -> None:
    hass = make_hass()
    c1 = make_coordinator("entry-1", [])
    empty = _async_remove_coordinator(hass, c1)
    assert empty is True


def test_group_entity_ids_maps_entities_to_coordinators() -> None:
    c1 = make_coordinator("entry-1", ["light.a", "light.b"])
    c2 = make_coordinator("entry-2", ["light.c"])
    result = _group_entity_ids([c1, c2], ["light.a", "light.c"])

    assert len(result) == 2
    entry_map = {coord.entry_id: ids for coord, ids in result}
    assert entry_map["entry-1"] == ["light.a"]
    assert entry_map["entry-2"] == ["light.c"]


def test_group_entity_ids_empty_list_returns_all_entities() -> None:
    c1 = make_coordinator("entry-1", ["light.a", "light.b"])
    result = _group_entity_ids([c1], [])

    assert len(result) == 1
    _coord, ids = result[0]
    assert set(ids) == {"light.a", "light.b"}


def test_group_entity_ids_skips_unmanaged_entities() -> None:
    c1 = make_coordinator("entry-1", ["light.a"])
    result = _group_entity_ids([c1], ["light.unmanaged"])
    assert result == []


@pytest.mark.asyncio
async def test_async_unload_services_removes_both_services() -> None:
    hass = make_hass()
    await async_register_services(hass)

    assert hass.services.has_service(DOMAIN, SERVICE_APPLY)
    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)

    await async_unload_services(hass)

    assert not hass.services.has_service(DOMAIN, SERVICE_APPLY)
    assert not hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)


@pytest.mark.asyncio
async def test_async_unload_services_is_idempotent() -> None:
    hass = make_hass()
    await async_unload_services(hass)
    await async_unload_services(hass)


def test_get_coordinators_returns_empty_when_none_registered() -> None:
    hass = make_hass()
    result = _get_coordinators(hass.data.get(DOMAIN, {}))
    assert result == {}


def test_async_register_services_is_idempotent() -> None:
    import asyncio

    hass = make_hass()
    asyncio.get_event_loop().run_until_complete(async_register_services(hass))
    asyncio.get_event_loop().run_until_complete(async_register_services(hass))
    assert hass.services.has_service(DOMAIN, SERVICE_APPLY)
