"""Unit tests for Adaptive Lighting services."""

# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingTypeArgument=false, reportUntypedFunctionDecorator=false, reportUnusedCallResult=false, reportCallIssue=false, reportMissingParameterType=false, reportArgumentType=false
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.adaptive_lighting_redux.const import (
    DOMAIN,
    SERVICE_APPLY,
    SERVICE_SET_MANUAL_CONTROL,
)
from custom_components.adaptive_lighting_redux.services import async_setup_services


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

    await async_setup_services(hass, coordinator)
    await hass.services.async_call(DOMAIN, SERVICE_APPLY)

    coordinator.async_refresh.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_set_manual_control_delegates_to_coordinator() -> None:
    hass = make_hass()
    coordinator = make_coordinator("entry-1", ["light.one"])

    await async_setup_services(hass, coordinator)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {"entity_id": ["light.one"], "manual_control": True},
    )

    coordinator.async_set_manual_control.assert_awaited_once_with(["light.one"], True)


@pytest.mark.asyncio
async def test_multiple_coordinators_apply_to_correct_lights() -> None:
    hass = make_hass()
    coordinator_one = make_coordinator("entry-1", ["light.one", "light.shared"])
    coordinator_two = make_coordinator("entry-2", ["light.two"])

    await async_setup_services(hass, coordinator_one)
    await async_setup_services(hass, coordinator_two)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_APPLY,
        {"entity_id": ["light.one", "light.two"]},
    )

    coordinator_one.async_refresh.assert_awaited_once_with(["light.one"])
    coordinator_two.async_refresh.assert_awaited_once_with(["light.two"])
