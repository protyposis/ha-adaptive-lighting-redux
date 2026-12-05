"""Unit tests for Adaptive Lighting services."""

# SimpleNamespace fakes stand in for Controller and HomeAssistant. spec'd MagicMocks
# do not help: Controller's public attributes are set in __init__, not declared on the
# class, so MagicMock(spec=Controller) rejects them. Replacing the header with inline
# cast(Controller, ...) / cast(HomeAssistant, ...) at fixture boundaries plus
# cast(AsyncMock, ...) at every assertion site trades one suppression for ~40 casts
# that erase the same type information without adding safety; see AGENTS.md.
# pyright: reportArgumentType=false
from __future__ import annotations

from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.adaptive_lighting_redux import services as services_module
from custom_components.adaptive_lighting_redux.const import (
    DOMAIN,
    SERVICE_SET_MANUAL_CONTROL,
)
from custom_components.adaptive_lighting_redux.services import (
    _async_remove_controller,
    _get_controllers,
    async_add_controller,
    async_register_services,
    async_unload_services,
)


class FakeServiceRegistry:
    """Minimal service registry for unit tests."""

    def __init__(self) -> None:
        self._handlers: dict[tuple[str, str], Callable[[Any], Awaitable[None]]] = {}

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


def make_controller(entry_id: str, entity_ids: list[str]) -> SimpleNamespace:
    """Create a controller stub."""
    return SimpleNamespace(
        entry_id=entry_id,
        managed_entity_ids=entity_ids,
        async_refresh=AsyncMock(),
        async_set_manual_control=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_set_manual_control_delegates_to_controller(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    controller = make_controller("entry-1", ["light.one"])

    await async_register_services(hass)
    async_add_controller(hass, controller)
    hass.data[DOMAIN]["light_owners"] = {"light.one": "entry-1"}
    monkeypatch.setattr(services_module, "expand_light_groups", lambda _hass, entity_ids: list(entity_ids))
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {"entity_id": ["light.one"], "manual_control": True},
    )

    controller.async_set_manual_control.assert_awaited_once_with(["light.one"], True)


@pytest.mark.asyncio
async def test_set_manual_control_expands_light_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    controller = make_controller("entry-1", ["light.a", "light.b"])

    await async_register_services(hass)
    async_add_controller(hass, controller)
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

    controller.async_set_manual_control.assert_awaited_once_with(["light.a", "light.b"], True)


@pytest.mark.asyncio
async def test_set_manual_control_routes_to_owning_controller(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    controller_one = make_controller("entry-1", ["light.a"])
    controller_two = make_controller("entry-2", ["light.b"])

    await async_register_services(hass)
    async_add_controller(hass, controller_one)
    async_add_controller(hass, controller_two)
    hass.data[DOMAIN]["light_owners"] = {"light.a": "entry-1", "light.b": "entry-2"}
    monkeypatch.setattr(
        services_module,
        "expand_light_groups",
        lambda _hass, entity_ids: ["light.a", "light.b"],
    )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {"entity_id": ["light.group"], "manual_control": False},
    )

    controller_one.async_set_manual_control.assert_awaited_once_with(["light.a"], False)
    controller_two.async_set_manual_control.assert_awaited_once_with(["light.b"], False)


@pytest.mark.asyncio
async def test_set_manual_control_by_controller_id_targets_all_managed_lights() -> None:
    hass = make_hass()
    controller = make_controller("entry-1", ["light.a", "light.b"])

    await async_register_services(hass)
    async_add_controller(hass, controller)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {"controller_id": ["entry-1"], "manual_control": True},
    )

    controller.async_set_manual_control.assert_awaited_once_with(["light.a", "light.b"], True)


@pytest.mark.asyncio
async def test_set_manual_control_unions_entity_id_and_controller_id(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    controller_one = make_controller("entry-1", ["light.a", "light.b"])
    controller_two = make_controller("entry-2", ["light.c"])

    await async_register_services(hass)
    async_add_controller(hass, controller_one)
    async_add_controller(hass, controller_two)
    hass.data[DOMAIN]["light_owners"] = {"light.a": "entry-1", "light.c": "entry-2"}
    monkeypatch.setattr(services_module, "expand_light_groups", lambda _hass, entity_ids: list(entity_ids))

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {
            "entity_id": ["light.a", "light.c"],
            "controller_id": ["entry-1"],
            "manual_control": True,
        },
    )

    awaited_one = controller_one.async_set_manual_control.await_args.args[0]
    assert set(awaited_one) == {"light.a", "light.b"}
    assert len(awaited_one) == 2
    controller_two.async_set_manual_control.assert_awaited_once_with(["light.c"], True)


@pytest.mark.asyncio
async def test_set_manual_control_rejects_unknown_controller_id() -> None:
    hass = make_hass()
    controller = make_controller("entry-1", ["light.a"])

    await async_register_services(hass)
    async_add_controller(hass, controller)
    with pytest.raises(services_module.ServiceValidationError) as error:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"controller_id": ["entry-does-not-exist"], "manual_control": True},
        )

    assert error.value.translation_key == "no_managed_target"
    controller.async_set_manual_control.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_manual_control_requires_target() -> None:
    hass = make_hass()
    await async_register_services(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"manual_control": True},
        )


def test_async_remove_controller_returns_false_when_others_remain() -> None:
    hass = make_hass()
    c1 = make_controller("entry-1", [])
    c2 = make_controller("entry-2", [])
    async_add_controller(hass, c1)
    async_add_controller(hass, c2)

    still_has_more = not _async_remove_controller(hass, c1)
    assert still_has_more is True


def test_async_remove_controller_returns_true_when_last_removed() -> None:
    hass = make_hass()
    c1 = make_controller("entry-1", [])
    async_add_controller(hass, c1)

    empty = _async_remove_controller(hass, c1)
    assert empty is True


def test_async_remove_controller_noop_for_unknown_controller() -> None:
    hass = make_hass()
    c1 = make_controller("entry-1", [])
    empty = _async_remove_controller(hass, c1)
    assert empty is True


@pytest.mark.asyncio
async def test_async_unload_services_removes_set_manual_control() -> None:
    hass = make_hass()
    await async_register_services(hass)

    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)

    await async_unload_services(hass)

    assert not hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)


@pytest.mark.asyncio
async def test_async_unload_services_is_idempotent() -> None:
    hass = make_hass()
    await async_unload_services(hass)
    await async_unload_services(hass)


def test_get_controllers_returns_empty_when_none_registered() -> None:
    hass = make_hass()
    result = _get_controllers(hass.data.get(DOMAIN, {}))
    assert result == {}


@pytest.mark.asyncio
async def test_async_register_services_is_idempotent() -> None:
    hass = make_hass()
    await async_register_services(hass)
    await async_register_services(hass)
    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)
