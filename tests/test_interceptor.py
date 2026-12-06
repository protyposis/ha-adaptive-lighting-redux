"""Unit tests for interceptor.py supersede + fast-path behaviors."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant, ServiceCall

from custom_components.adaptive_lighting_redux.const import DOMAIN, WorkaroundType
from custom_components.adaptive_lighting_redux.dispatcher import (
    Dispatcher,
    ManualStateChanged,
    ManualTransition,
)
from custom_components.adaptive_lighting_redux.hass_utils import INTERCEPT_SUPPRESS
from custom_components.adaptive_lighting_redux.interceptor import (
    _async_intercept_light_service,
)
from custom_components.adaptive_lighting_redux.managed_light import LightOverrides, ManagedLight


def make_hass(entity_id: str = "light.test") -> HomeAssistant:
    def async_create_task(coro: Coroutine[object, object, object], **_kwargs: object) -> asyncio.Future[None]:
        fut: asyncio.Future[None] = asyncio.get_event_loop().create_future()
        fut.set_result(None)
        coro.close()
        return fut

    hass = MagicMock()
    hass.states = MagicMock()
    hass.states.get = MagicMock(return_value=None)
    hass.services = MagicMock()
    hass.async_create_task = MagicMock(side_effect=async_create_task)
    hass.config.time_zone = "UTC"
    hass.data = {
        DOMAIN: {
            "context_tracker": {},
            "interceptor_refcount": 1,
            "interceptor_unsubs": None,
            "service_call_dispatcher_refcount": 0,
            "service_call_dispatcher_unsub": None,
            "light_owners": {entity_id: "entry-1"},
        }
    }
    return cast(HomeAssistant, hass)


def make_light(entity_id: str) -> ManagedLight:
    light = ManagedLight(
        entity_id=entity_id,
        overrides=LightOverrides(),
        workaround=WorkaroundType.NONE,
    )
    light.is_on = False
    return light


def make_call(entity_id: str, data: dict | None = None) -> ServiceCall:
    return cast(
        ServiceCall,
        SimpleNamespace(
            context=SimpleNamespace(id="non-al-ctx-123", user_id=None),
            service="turn_on",
            data={"entity_id": entity_id, **(data or {})},
        ),
    )


@pytest.mark.asyncio
async def test_interceptor_workaround_supersede(monkeypatch: pytest.MonkeyPatch) -> None:
    entity_id = "light.test"
    hass = make_hass(entity_id)

    light = make_light(entity_id)

    dispatcher = Dispatcher()
    controller = MagicMock()
    controller.dispatcher = dispatcher
    controller.get_light = MagicMock(return_value=light)
    controller.get_turn_on_transition = MagicMock(return_value=None)
    controller.async_compute_adaptive_patch = AsyncMock(return_value={"brightness": 200})
    controller.light_controller.get_workaround_type = MagicMock(return_value=WorkaroundType.TRADFRI)
    controller.light_controller.async_apply_turn_on_with_patch = AsyncMock()

    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}

    call_count = 0

    def make_task_side_effect(coro: Coroutine[object, object, object], **_kw: object) -> asyncio.Future[None]:
        nonlocal call_count
        call_count += 1
        loop = asyncio.get_event_loop()
        fut: asyncio.Future[None] = loop.create_future()
        if call_count == 1:
            fut.cancel()
        else:
            fut.set_result(None)
        coro.close()
        return fut

    monkeypatch.setattr(hass, "async_create_task", MagicMock(side_effect=make_task_side_effect))

    data1: dict[str, object] = {"entity_id": entity_id}
    call1 = make_call(entity_id)

    with (
        __import__("unittest.mock", fromlist=["patch"]).patch(
            "custom_components.adaptive_lighting_redux.interceptor.extract_target_entity_ids",
            return_value=[entity_id],
        ),
        __import__("unittest.mock", fromlist=["patch"]).patch(
            "custom_components.adaptive_lighting_redux.interceptor.is_light_group",
            return_value=False,
        ),
    ):
        result1 = await _async_intercept_light_service(hass, "turn_on", call1, data1)

    assert result1 == INTERCEPT_SUPPRESS

    call_count = 0
    data2: dict[str, object] = {"entity_id": entity_id}
    call2 = make_call(entity_id)

    with (
        __import__("unittest.mock", fromlist=["patch"]).patch(
            "custom_components.adaptive_lighting_redux.interceptor.extract_target_entity_ids",
            return_value=[entity_id],
        ),
        __import__("unittest.mock", fromlist=["patch"]).patch(
            "custom_components.adaptive_lighting_redux.interceptor.is_light_group",
            return_value=False,
        ),
    ):
        result2 = await _async_intercept_light_service(hass, "turn_on", call2, data2)

    assert result2 == INTERCEPT_SUPPRESS


@pytest.mark.asyncio
async def test_interceptor_fast_path_publishes_activated() -> None:
    entity_id = "light.test"
    hass = make_hass(entity_id)

    light = make_light(entity_id)

    dispatcher = Dispatcher()
    controller = MagicMock()
    controller.dispatcher = dispatcher
    controller.get_light = MagicMock(return_value=light)
    controller.get_turn_on_transition = MagicMock(return_value=None)
    controller.async_compute_adaptive_patch = AsyncMock(return_value={"brightness": 200})
    controller.light_controller.get_workaround_type = MagicMock(return_value=WorkaroundType.NONE)

    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}

    manual_events: list[ManualStateChanged] = []
    dispatcher.subscribe(ManualStateChanged, manual_events.append)

    data: dict[str, object] = {"entity_id": entity_id, "brightness": 128}
    call = make_call(entity_id, {"brightness": 128})

    with (
        __import__("unittest.mock", fromlist=["patch"]).patch(
            "custom_components.adaptive_lighting_redux.interceptor.extract_target_entity_ids",
            return_value=[entity_id],
        ),
        __import__("unittest.mock", fromlist=["patch"]).patch(
            "custom_components.adaptive_lighting_redux.interceptor.is_light_group",
            return_value=False,
        ),
    ):
        await _async_intercept_light_service(hass, "turn_on", call, data)

    assert len(manual_events) == 1
    assert manual_events[0].entity_id == entity_id
    assert manual_events[0].transition == ManualTransition.ACTIVATED
