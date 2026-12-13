"""Unit tests for the global light service interceptor."""

# SimpleNamespace fakes stand in for Controller, ManagedLight, and LightAdapter.
# spec'd MagicMocks do not help: these classes' public attributes are set in __init__,
# so spec=Controller rejects them. Inline cast(...) at fixture boundaries trades one
# suppression for ~15 casts (plus secondary errors at ServiceCall shapes) without
# adding type safety. See AGENTS.md.
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import Context, ServiceCall

import custom_components.adaptive_lighting_redux.interceptor as integration
from custom_components.adaptive_lighting_redux.const import DOMAIN
from custom_components.adaptive_lighting_redux.context import is_alx_context, make_alx_context
from custom_components.adaptive_lighting_redux.hass_utils import INTERCEPT_PASS, INTERCEPT_SUPPRESS
from custom_components.adaptive_lighting_redux.light_adapter import LightAdapter


def make_hass() -> SimpleNamespace:
    import asyncio
    from collections.abc import Coroutine

    def async_create_task(coro: Coroutine[object, object, object], **_kw: object) -> asyncio.Task[object]:
        return asyncio.get_event_loop().create_task(coro)

    return SimpleNamespace(
        data={DOMAIN: {"controllers": {}}},
        services=SimpleNamespace(async_call=AsyncMock()),
        states=SimpleNamespace(get=MagicMock(return_value=None)),
        async_create_task=MagicMock(side_effect=async_create_task),
    )


def make_light() -> SimpleNamespace:
    return SimpleNamespace(
        capabilities=object(),
        mark_manual=MagicMock(return_value=False),
        reset_manual=MagicMock(),
        async_fetch_capabilities=AsyncMock(),
        record_applied=MagicMock(),
        mark_transition=MagicMock(),
        cancel_inflight=MagicMock(),
        set_inflight_task=MagicMock(),
    )


def make_controller(
    hass: SimpleNamespace,
    entry_id: str,
    lights: dict[str, SimpleNamespace],
    patch_by_entity: dict[str, dict[str, object]],
) -> SimpleNamespace:
    return SimpleNamespace(
        entry_id=entry_id,
        adaptation_clock=MagicMock(return_value=datetime(2026, 6, 21, 12, tzinfo=UTC)),
        _lights=lights,
        is_enabled=MagicMock(return_value=True),
        get_light=lambda entity_id: lights.get(entity_id),
        get_turn_on_transition=lambda entity_id: None,
        light_controller=LightAdapter(hass),
        async_compute_adaptive_patch=AsyncMock(
            side_effect=lambda entity_id, **_kwargs: dict(patch_by_entity[entity_id])
        ),
        dispatcher=SimpleNamespace(dispatch=MagicMock()),
    )


def make_service_call(
    hass: SimpleNamespace,
    service: str,
    data: dict[str, object],
    *,
    context: Context | None = None,
) -> ServiceCall:
    return ServiceCall(hass, "light", service, data, context=context)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["toggle", "stale_owner", "missing_light", "already_on", "no_patch"])
async def test_single_light_interceptor_passes_through_without_adaptation(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    hass = make_hass()
    entity_id = "light.kitchen"
    data = {"entity_id": entity_id}
    service = "toggle" if case == "toggle" else "turn_on"
    light = make_light()
    controller = make_controller(hass, "entry-1", {entity_id: light}, {entity_id: {"brightness": 200}})
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {entity_id: "missing-entry" if case == "stale_owner" else "entry-1"}
    if case == "missing_light":
        controller._lights.clear()
    elif case == "already_on":
        hass.states.get.return_value = SimpleNamespace(state=STATE_ON)
    elif case == "no_patch":
        controller.async_compute_adaptive_patch = AsyncMock(return_value=None)
    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: [entity_id])
    monkeypatch.setattr(integration, "is_light_group", lambda *_args: False)
    call = make_service_call(hass, service, data)

    assert await integration._async_intercept_light_service(hass, service, call, data) == INTERCEPT_PASS
    assert call.data == data
    hass.services.async_call.assert_not_called()
    light.record_applied.assert_not_called()


@pytest.mark.asyncio
async def test_group_passes_through_lights_with_stale_ownership(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    controller = make_controller(hass, "entry-1", {}, {})
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {"light.a": "missing-entry", "light.b": "entry-1"}
    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: ["light.a", "light.b"])
    monkeypatch.setattr(integration, "is_light_group", lambda *_args: True)
    data = {"entity_id": "light.group"}
    call = make_service_call(hass, "turn_on", data)

    assert await integration._async_intercept_light_service(hass, "turn_on", call, data) == INTERCEPT_SUPPRESS
    assert [child.args[2] for child in hass.services.async_call.await_args_list] == [
        {"entity_id": "light.a"},
        {"entity_id": "light.b"},
    ]
    controller.async_compute_adaptive_patch.assert_not_called()


@pytest.mark.asyncio
async def test_passes_through_alx_context_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    data = {"entity_id": "light.kitchen", "params": {"brightness": 123}}
    call = make_service_call(
        hass,
        "turn_on",
        data,
        context=make_alx_context(hass),
    )

    def fail_extract(*_args: object, **_kwargs: object) -> list[str]:
        raise AssertionError("extract_target_entity_ids should not run for AL contexts")

    monkeypatch.setattr(integration, "extract_target_entity_ids", fail_extract)

    result = await integration._async_intercept_light_service(hass, "turn_on", call, data)

    assert result == INTERCEPT_PASS
    assert data == {"entity_id": "light.kitchen", "params": {"brightness": 123}}
    hass.services.async_call.assert_not_awaited()


@pytest.mark.asyncio
async def test_single_managed_leaf_no_group_mutates_in_place_with_adaptive_patch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hass = make_hass()
    data = {"entity_id": "light.kitchen", "params": {"brightness": 50}}
    light = make_light()
    controller = make_controller(
        hass,
        "entry-1",
        {"light.kitchen": light},
        {"light.kitchen": {"brightness": 200, "color_temp_kelvin": 4000}},
    )
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {"light.kitchen": "entry-1"}
    call = make_service_call(hass, "turn_on", data)

    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: ["light.kitchen"])
    monkeypatch.setattr(integration, "is_light_group", lambda *_args: False)

    result = await integration._async_intercept_light_service(hass, "turn_on", call, data)

    assert result == INTERCEPT_PASS
    assert data == {"entity_id": "light.kitchen", "params": {"brightness": 50}}
    assert call.data == {
        "entity_id": "light.kitchen",
        "params": {"brightness": 200, "color_temp_kelvin": 4000},
    }
    assert call.data is not data
    light.reset_manual.assert_not_called()
    light.mark_manual.assert_called_once_with(brightness=True, color=False)
    controller.async_compute_adaptive_patch.assert_awaited_once_with("light.kitchen")
    hass.services.async_call.assert_not_awaited()


@pytest.mark.asyncio
async def test_single_managed_leaf_without_user_attrs_does_not_touch_manual_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hass = make_hass()
    data: dict[str, object] = {"entity_id": "light.kitchen", "params": {}}
    light = make_light()
    controller = make_controller(
        hass,
        "entry-1",
        {"light.kitchen": light},
        {"light.kitchen": {"brightness": 200, "color_temp_kelvin": 4000}},
    )
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {"light.kitchen": "entry-1"}
    call = make_service_call(hass, "turn_on", data)

    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: ["light.kitchen"])
    monkeypatch.setattr(integration, "is_light_group", lambda *_args: False)

    result = await integration._async_intercept_light_service(hass, "turn_on", call, data)

    assert result == INTERCEPT_PASS
    light.reset_manual.assert_not_called()
    light.mark_manual.assert_not_called()


@pytest.mark.asyncio
async def test_group_call_suppresses_and_fans_out_to_owned_children(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    light_a = make_light()
    light_b = make_light()
    controller = make_controller(
        hass,
        "entry-1",
        {"light.a": light_a, "light.b": light_b},
        {
            "light.a": {"brightness": 201, "color_temp_kelvin": 3100},
            "light.b": {"brightness": 202, "color_temp_kelvin": 3200},
        },
    )
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {"light.a": "entry-1", "light.b": "entry-1"}
    data = {"entity_id": ["light.group_all"]}
    call = make_service_call(hass, "turn_on", data, context=Context(user_id="user-1", id="ctx-1"))

    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: ["light.a", "light.b"])
    monkeypatch.setattr(integration, "is_light_group", lambda _hass, entity_id: entity_id == "light.group_all")

    result = await integration._async_intercept_light_service(hass, "turn_on", call, data)

    assert result == INTERCEPT_SUPPRESS
    assert hass.services.async_call.await_count == 2

    first_call = hass.services.async_call.await_args_list[0]
    second_call = hass.services.async_call.await_args_list[1]

    assert first_call.args == (
        "light",
        "turn_on",
        {"entity_id": "light.a", "brightness": 201, "color_temp_kelvin": 3100},
    )
    assert second_call.args == (
        "light",
        "turn_on",
        {"entity_id": "light.b", "brightness": 202, "color_temp_kelvin": 3200},
    )

    for awaited in hass.services.async_call.await_args_list:
        assert awaited.kwargs["blocking"] is False
        child_context = awaited.kwargs["context"]
        assert is_alx_context(hass, child_context.id)
        assert child_context.user_id == "user-1"
        assert child_context.parent_id == "ctx-1"


@pytest.mark.asyncio
async def test_cross_controller_group_routes_each_leaf_to_owning_controller(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    controller_a = make_controller(
        hass,
        "entry-a",
        {"light.a": make_light()},
        {"light.a": {"brightness": 110, "color_temp_kelvin": 4100}},
    )
    controller_b = make_controller(
        hass,
        "entry-b",
        {"light.b": make_light()},
        {"light.b": {"brightness": 220, "color_temp_kelvin": 5200}},
    )
    hass.data[DOMAIN]["controllers"] = {"entry-a": controller_a, "entry-b": controller_b}
    hass.data[DOMAIN]["light_owners"] = {"light.a": "entry-a", "light.b": "entry-b"}
    call = make_service_call(hass, "turn_on", {"entity_id": "light.group_all"})

    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: ["light.a", "light.b"])
    monkeypatch.setattr(integration, "is_light_group", lambda _hass, entity_id: entity_id == "light.group_all")

    result = await integration._async_intercept_light_service(hass, "turn_on", call, {"entity_id": "light.group_all"})

    assert result == INTERCEPT_SUPPRESS
    controller_a.async_compute_adaptive_patch.assert_awaited_once_with(
        "light.a", at=controller_a.adaptation_clock.return_value
    )
    controller_b.async_compute_adaptive_patch.assert_awaited_once_with(
        "light.b", at=controller_b.adaptation_clock.return_value
    )
    assert hass.services.async_call.await_args_list[0].args[2]["brightness"] == 110
    assert hass.services.async_call.await_args_list[1].args[2]["brightness"] == 220


@pytest.mark.asyncio
async def test_foreign_leaves_in_group_get_passthrough_with_original_user_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hass = make_hass()
    controller = make_controller(
        hass,
        "entry-1",
        {"light.al": make_light()},
        {"light.al": {"brightness": 150, "color_temp_kelvin": 3500}},
    )
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {"light.al": "entry-1"}
    original_context = Context(user_id="user-77", parent_id="parent-44", id="ctx-22")
    data = {"entity_id": "light.group_all", "brightness": 88}
    call = make_service_call(hass, "turn_on", data, context=original_context)

    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: ["light.al", "light.foreign"])
    monkeypatch.setattr(integration, "is_light_group", lambda _hass, entity_id: entity_id == "light.group_all")

    result = await integration._async_intercept_light_service(hass, "turn_on", call, data)

    assert result == INTERCEPT_SUPPRESS
    assert hass.services.async_call.await_count == 2
    foreign_call = hass.services.async_call.await_args_list[1]
    assert foreign_call.args == ("light", "turn_on", {"entity_id": "light.foreign", "brightness": 88})
    assert foreign_call.kwargs["context"] is original_context
    assert foreign_call.kwargs["context"].user_id == "user-77"
    assert foreign_call.kwargs["context"].parent_id == "parent-44"


@pytest.mark.asyncio
async def test_area_turn_on_passes_through_if_disabled_during_patch_computation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hass = make_hass()
    entity_id = "light.kitchen"
    light = make_light()
    controller = make_controller(hass, "entry-1", {entity_id: light}, {})
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {entity_id: "entry-1"}

    async def compute_patch(_entity_id: str, *, at: datetime) -> dict[str, object]:
        controller.is_enabled.return_value = False
        return {"brightness": 200}

    controller.async_compute_adaptive_patch.side_effect = compute_patch
    data = {"area_id": "kitchen", "transition": 0.5}
    call = make_service_call(hass, "turn_on", data)
    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: [entity_id])

    assert await integration._async_intercept_light_service(hass, "turn_on", call, data) == INTERCEPT_SUPPRESS
    hass.services.async_call.assert_awaited_once_with(
        "light", "turn_on", {"entity_id": entity_id, "transition": 0.5}, blocking=False, context=call.context
    )
    light.record_applied.assert_not_called()


@pytest.mark.asyncio
async def test_toggle_on_group_splits_off_and_on_children(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    controller = make_controller(
        hass,
        "entry-1",
        {"light.on_leaf": make_light(), "light.off_leaf": make_light()},
        {"light.off_leaf": {"brightness": 199, "color_temp_kelvin": 2999}},
    )
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {"light.on_leaf": "entry-1", "light.off_leaf": "entry-1"}
    hass.states.get.side_effect = lambda entity_id: SimpleNamespace(
        state=STATE_ON if entity_id == "light.on_leaf" else STATE_OFF
    )
    data = {"entity_id": "light.group_all"}
    call = make_service_call(hass, "toggle", data, context=Context(id="ctx-toggle"))

    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: ["light.on_leaf", "light.off_leaf"])
    monkeypatch.setattr(integration, "is_light_group", lambda _hass, entity_id: entity_id == "light.group_all")

    result = await integration._async_intercept_light_service(hass, "toggle", call, data)

    assert result == INTERCEPT_SUPPRESS
    assert hass.services.async_call.await_args_list[0].args == (
        "light",
        "toggle",
        {"entity_id": "light.on_leaf"},
    )
    assert hass.services.async_call.await_args_list[1].args == (
        "light",
        "turn_on",
        {"entity_id": "light.off_leaf", "brightness": 199, "color_temp_kelvin": 2999},
    )


@pytest.mark.asyncio
async def test_explicit_brightness_in_group_call_marks_each_owned_child_manual(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hass = make_hass()
    events: list[str] = []

    def record_mark(entity_id: str) -> MagicMock:
        return MagicMock(side_effect=lambda **_kwargs: events.append(f"mark:{entity_id}"))

    light_a = make_light()
    light_a.mark_manual = record_mark("light.a")
    light_b = make_light()
    light_b.mark_manual = record_mark("light.b")

    controller = make_controller(
        hass,
        "entry-1",
        {"light.a": light_a, "light.b": light_b},
        {
            "light.a": {"color_temp_kelvin": 3200},
            "light.b": {"color_temp_kelvin": 3300},
        },
    )
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {"light.a": "entry-1", "light.b": "entry-1"}

    async def capture_call(domain: str, service: str, service_data: dict[str, object], **kwargs: object) -> None:
        _ = domain, service, kwargs
        events.append(f"call:{service_data['entity_id']}")

    hass.services.async_call = AsyncMock(side_effect=capture_call)
    data = {"entity_id": "light.group_all", "brightness": 100}
    call = make_service_call(hass, "turn_on", data)

    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: ["light.a", "light.b"])
    monkeypatch.setattr(integration, "is_light_group", lambda _hass, entity_id: entity_id == "light.group_all")

    result = await integration._async_intercept_light_service(hass, "turn_on", call, data)

    assert result == INTERCEPT_SUPPRESS
    light_a.mark_manual.assert_called_once_with(brightness=True, color=False)
    light_b.mark_manual.assert_called_once_with(brightness=True, color=False)
    assert events == ["mark:light.a", "call:light.a", "mark:light.b", "call:light.b"]


@pytest.mark.asyncio
async def test_single_managed_leaf_preserves_explicit_user_transition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hass = make_hass()
    data = {"entity_id": "light.kitchen", "params": {"brightness": 50, "transition": 5}}
    light = make_light()
    controller = make_controller(
        hass,
        "entry-1",
        {"light.kitchen": light},
        {"light.kitchen": {"brightness": 200, "color_temp_kelvin": 4000}},
    )
    hass.data[DOMAIN]["controllers"] = {"entry-1": controller}
    hass.data[DOMAIN]["light_owners"] = {"light.kitchen": "entry-1"}
    call = make_service_call(hass, "turn_on", data)

    monkeypatch.setattr(integration, "extract_target_entity_ids", lambda *_args: ["light.kitchen"])
    monkeypatch.setattr(integration, "is_light_group", lambda *_args: False)

    result = await integration._async_intercept_light_service(hass, "turn_on", call, data)

    assert result == INTERCEPT_PASS
    assert data == {"entity_id": "light.kitchen", "params": {"brightness": 50, "transition": 5}}
    assert call.data == {
        "entity_id": "light.kitchen",
        "params": {"brightness": 200, "color_temp_kelvin": 4000, "transition": 5},
    }
    assert call.data is not data


@pytest.mark.asyncio
async def test_global_interceptor_refcount_install_uninstall(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = make_hass()
    install_events: list[str] = []

    def fake_setup_service_call_interceptor(
        _hass: object,
        domain: str,
        service: str,
        _intercept_func: object,
    ) -> object:
        install_events.append(f"install:{domain}.{service}")

        def unsubscribe() -> None:
            install_events.append(f"uninstall:{domain}.{service}")

        return unsubscribe

    monkeypatch.setattr(integration, "setup_service_call_interceptor", fake_setup_service_call_interceptor)

    integration.ensure_global_state(hass)
    await integration.install_global_interceptor(hass)
    await integration.install_global_interceptor(hass)

    assert install_events == ["install:light.turn_on", "install:light.toggle"]
    assert hass.data[DOMAIN]["interceptor_refcount"] == 2

    await integration.uninstall_global_interceptor(hass)
    assert install_events == ["install:light.turn_on", "install:light.toggle"]
    assert hass.data[DOMAIN]["interceptor_refcount"] == 1

    await integration.uninstall_global_interceptor(hass)

    assert install_events == [
        "install:light.turn_on",
        "install:light.toggle",
        "uninstall:light.turn_on",
        "uninstall:light.toggle",
    ]
    assert hass.data[DOMAIN]["interceptor_refcount"] == 0
    assert hass.data[DOMAIN]["interceptor_unsubs"] is None

    await integration.uninstall_global_interceptor(hass)
    assert hass.data[DOMAIN]["interceptor_refcount"] == 0


@pytest.mark.asyncio
async def test_uninstall_service_dispatcher_without_install_is_safe() -> None:
    hass = make_hass()
    await integration.uninstall_global_service_call_dispatcher(hass)
    assert hass.data[DOMAIN]["service_call_dispatcher_refcount"] == 0
