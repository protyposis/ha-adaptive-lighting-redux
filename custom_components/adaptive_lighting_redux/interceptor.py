"""Global light service interceptor helpers."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING

from homeassistant.const import (
    ATTR_AREA_ID,
    ATTR_DEVICE_ID,
    ATTR_DOMAIN,
    ATTR_ENTITY_ID,
    ATTR_FLOOR_ID,
    ATTR_LABEL_ID,
    ATTR_SERVICE,
    ATTR_SERVICE_DATA,
    EVENT_CALL_SERVICE,
    SERVICE_TURN_ON,
    STATE_ON,
)
from homeassistant.core import Event, HomeAssistant, ServiceCall, State, callback
from homeassistant.util import dt as dt_util
from homeassistant.util.read_only_dict import ReadOnlyDict

from .const import BRIGHTNESS_ATTRS, COLOR_ATTRS, DOMAIN, TRANSITION_SAFETY_MARGIN_S, WorkaroundType
from .context import is_alx_context, make_alx_context, track_intercepted_turn_on
from .dispatcher import ManualStateChanged, ManualTransition
from .group_expansion import expand_light_groups, extract_target_entity_ids, is_light_group
from .hass_utils import INTERCEPT_PASS, INTERCEPT_SUPPRESS, InterceptResult, setup_service_call_interceptor
from .light_workarounds import _coerce_transition

if TYPE_CHECKING:
    from .controller import Controller
    from .managed_light import ManagedLight

_LOGGER = logging.getLogger(__name__)

_INTERCEPT_TARGET_KEYS = {ATTR_ENTITY_ID, ATTR_AREA_ID, ATTR_DEVICE_ID, ATTR_LABEL_ID, ATTR_FLOOR_ID}
_ADJUSTMENT_KEYS = BRIGHTNESS_ATTRS | COLOR_ATTRS | {"transition"}


@callback
def ensure_global_state(hass: HomeAssistant) -> None:
    """Idempotently initialize hass.data[DOMAIN] containers."""
    store = hass.data.setdefault(DOMAIN, {})
    store.setdefault("light_owners", {})
    store.setdefault("interceptor_refcount", 0)
    store.setdefault("interceptor_unsubs", None)
    store.setdefault("service_call_dispatcher_refcount", 0)
    store.setdefault("service_call_dispatcher_unsub", None)


async def install_global_interceptor(hass: HomeAssistant) -> None:
    """Register the single global light.turn_on + light.toggle interceptor."""
    ensure_global_state(hass)
    store = hass.data[DOMAIN]
    refcount = int(store["interceptor_refcount"])
    if refcount == 0:
        store["interceptor_unsubs"] = [
            setup_service_call_interceptor(
                hass,
                "light",
                "turn_on",
                lambda call, data: _async_intercept_light_service(hass, "turn_on", call, data),
            ),
            setup_service_call_interceptor(
                hass,
                "light",
                "toggle",
                lambda call, data: _async_intercept_light_service(hass, "toggle", call, data),
            ),
        ]
    store["interceptor_refcount"] = refcount + 1


async def uninstall_global_interceptor(hass: HomeAssistant) -> None:
    """Unregister the global interceptor when the last entry unloads."""
    ensure_global_state(hass)
    store = hass.data[DOMAIN]
    refcount = int(store["interceptor_refcount"])
    if refcount <= 0:
        store["interceptor_refcount"] = 0
        return

    refcount -= 1
    store["interceptor_refcount"] = refcount
    if refcount != 0:
        return

    raw_unsubs = store.get("interceptor_unsubs")
    unsubs = raw_unsubs if isinstance(raw_unsubs, list) else []
    for unsub in unsubs:
        unsub()
    store["interceptor_unsubs"] = None


@callback
def install_global_service_call_dispatcher(hass: HomeAssistant) -> None:
    """Register the single EVENT_CALL_SERVICE listener that fans out to controllers.

    Detects manual light.turn_on calls (i.e. those NOT issued via an AL context),
    expands group targets to leaves once, and dispatches each leaf to its owning
    controller's manual-state handler. Refcounted; the bus subscription is created
    on first install and torn down when the last entry unloads.
    """
    ensure_global_state(hass)
    store = hass.data[DOMAIN]
    refcount = int(store["service_call_dispatcher_refcount"])
    if refcount == 0:

        @callback
        def _is_light_turn_on(data: Mapping[str, object]) -> bool:
            return data.get(ATTR_DOMAIN) == "light" and data.get(ATTR_SERVICE) == SERVICE_TURN_ON

        @callback
        def _on_event(event: Event) -> None:
            _async_dispatch_service_call(hass, event)

        store["service_call_dispatcher_unsub"] = hass.bus.async_listen(
            EVENT_CALL_SERVICE, _on_event, event_filter=_is_light_turn_on
        )
    store["service_call_dispatcher_refcount"] = refcount + 1


async def uninstall_global_service_call_dispatcher(hass: HomeAssistant) -> None:
    """Unregister the global service-call dispatcher when the last entry unloads."""
    ensure_global_state(hass)
    store = hass.data[DOMAIN]
    refcount = int(store["service_call_dispatcher_refcount"])
    if refcount <= 0:
        store["service_call_dispatcher_refcount"] = 0
        return

    refcount -= 1
    store["service_call_dispatcher_refcount"] = refcount
    if refcount != 0:
        return

    unsub = store.get("service_call_dispatcher_unsub")
    if callable(unsub):
        unsub()
    store["service_call_dispatcher_unsub"] = None


def _async_dispatch_service_call(hass: HomeAssistant, event: Event) -> None:
    context_id: str = event.context.id if event.context else ""
    if is_alx_context(hass, context_id):
        return

    raw_service_data = event.data.get(ATTR_SERVICE_DATA) or {}
    service_data: Mapping[str, object] = raw_service_data if isinstance(raw_service_data, Mapping) else {}

    raw_entity_id = service_data.get(ATTR_ENTITY_ID)
    if raw_entity_id is None:
        return
    entity_ids: list[str] = (
        [raw_entity_id]
        if isinstance(raw_entity_id, str)
        else [str(e) for e in raw_entity_id]
        if isinstance(raw_entity_id, (list, tuple))
        else []
    )
    if not entity_ids:
        return

    has_brightness, has_color = _manual_attr_flags(service_data)

    ensure_global_state(hass)
    store = hass.data[DOMAIN]
    owners: dict[str, str] = store["light_owners"]
    controllers_obj = store.get("controllers", {})
    if not isinstance(controllers_obj, dict):
        return

    for leaf_entity_id in expand_light_groups(hass, entity_ids):
        owner_entry_id = owners.get(leaf_entity_id)
        if owner_entry_id is None:
            continue
        controller = controllers_obj.get(owner_entry_id)
        if controller is None:
            continue
        transition = controller.handle_manual_service_call_for_entity(
            leaf_entity_id,
            context_id=context_id,
            has_brightness=has_brightness,
            has_color=has_color,
        )
        if transition is not None:
            controller.dispatcher.dispatch(ManualStateChanged(entity_id=leaf_entity_id, transition=transition))


async def _async_intercept_light_service(
    hass: HomeAssistant,
    service: str,
    call: ServiceCall,
    data: Mapping[str, object],
) -> InterceptResult:
    """Globally intercept light.turn_on and light.toggle calls."""
    context_id = call.context.id if call.context else ""
    if is_alx_context(hass, context_id):
        return INTERCEPT_PASS

    targets = extract_target_entity_ids(hass, data)
    ensure_global_state(hass)
    store = hass.data[DOMAIN]
    owners: dict[str, str] = store["light_owners"]
    managed_leaves = [entity_id for entity_id in targets if entity_id in owners]

    # extract_target_entity_ids already expands groups, so an empty
    # managed_leaves means no reachable light from this call -
    # skip is_light_group / target-selector probes (both walk registries).
    if not managed_leaves:
        return INTERCEPT_PASS

    foreign_leaves = [entity_id for entity_id in targets if entity_id not in owners]
    was_group_call = any(
        is_light_group(hass, entity_id) for entity_id in _entity_ids_from_value(call.data.get(ATTR_ENTITY_ID))
    )
    has_target_selector = any(key in call.data for key in _INTERCEPT_TARGET_KEYS - {ATTR_ENTITY_ID})

    if len(managed_leaves) == 1 and len(targets) == 1 and not was_group_call and not has_target_selector:
        if service == "toggle":
            return INTERCEPT_PASS

        controllers = store.get("controllers", {})
        entity_id = managed_leaves[0]
        controller = _lookup_owner_controller(controllers, owners, entity_id)
        if controller is None:
            return INTERCEPT_PASS

        light = controller.get_light(entity_id)
        if light is None:
            return INTERCEPT_PASS

        light_state = hass.states.get(entity_id)
        if light_state is not None and light_state.state == STATE_ON:
            return INTERCEPT_PASS

        has_brightness, has_color = _manual_attr_flags(data)
        if has_brightness or has_color:
            _LOGGER.debug(
                "interceptor: %s turn-on carries user attrs (brightness=%s color=%s) — marking manual before inject",
                entity_id,
                has_brightness,
                has_color,
            )
            activated = light.mark_manual(brightness=has_brightness, color=has_color)
            transition = ManualTransition.ACTIVATED if activated else ManualTransition.REFRESH
            controller.dispatcher.dispatch(ManualStateChanged(entity_id=entity_id, transition=transition))

        if light.capabilities is None:
            await light.async_fetch_capabilities(hass)

        patch = await controller.async_compute_adaptive_patch(entity_id)
        if patch is None:
            return INTERCEPT_PASS

        user_transition = _user_transition_or_none(data)
        effective_transition = (
            user_transition if user_transition is not None else controller.get_turn_on_transition(entity_id)
        )
        _log_turn_on_rewrite(
            entity_id,
            "single-target",
            was_off=True,
            patch=patch,
            transition=effective_transition,
            user_transition=user_transition,
        )
        plugin_type = controller.light_controller.get_workaround_type(entity_id)
        if plugin_type == WorkaroundType.NONE:
            mutable_data = _mutable_call_data(call, data)
            params = _mutable_service_data(mutable_data)
            params.update(patch)
            if effective_transition is not None:
                params["transition"] = effective_transition
            light.record_applied(params)
            track_intercepted_turn_on(hass, context_id, entity_id)
            light.mark_transition(dt_util.utcnow(), effective_transition or 0, TRANSITION_SAFETY_MARGIN_S)
            return INTERCEPT_PASS

        light.cancel_inflight()  # sync; supersede previous in-flight workaround
        task = hass.async_create_task(
            controller.light_controller.async_apply_turn_on_with_patch(
                entity_id,
                patch,
                transition=effective_transition,
                was_off=True,
                parent_context=call.context,
            )
        )
        light.set_inflight_task(task)
        try:
            await task
        except asyncio.CancelledError:
            # Superseded — still suppress HA's original handler
            return INTERCEPT_SUPPRESS
        light.record_applied(_combined_user_data(data))
        light.record_applied(patch)
        light.mark_transition(dt_util.utcnow(), effective_transition or 0, TRANSITION_SAFETY_MARGIN_S)
        return INTERCEPT_SUPPRESS

    controllers = store.get("controllers", {})
    base_service_data = _service_data_without_targets(data)
    has_brightness, has_color = _manual_attr_flags(data)
    user_transition = _user_transition_or_none(data)
    adaptation_times: dict[str, datetime] = {}

    async def compute_group_patch(controller: Controller, entity_id: str) -> dict[str, object] | None:
        at = adaptation_times.get(controller.entry_id)
        if at is None:
            at = controller.adaptation_clock()
            adaptation_times[controller.entry_id] = at
        return await controller.async_compute_adaptive_patch(entity_id, at=at)

    if (
        service == SERVICE_TURN_ON
        and not has_target_selector
        and (has_brightness or has_color)
        and _ADJUSTMENT_KEYS.issuperset(base_service_data)
        and await _async_prepare_adjustment_passthrough(
            hass, controllers, owners, managed_leaves, base_service_data, user_transition, compute_group_patch
        )
    ):
        if was_group_call:
            # Keep the same deduplicated leaf targets as the split path.
            call.data = ReadOnlyDict({**data, ATTR_ENTITY_ID: targets})
        return INTERCEPT_PASS

    for entity_id in managed_leaves:
        owner_entry_id = owners.get(entity_id)
        if owner_entry_id is None or not isinstance(controllers, dict):
            foreign_leaves.append(entity_id)
            continue
        controller = controllers.get(owner_entry_id)
        if controller is None:
            foreign_leaves.append(entity_id)
            continue

        light = controller.get_light(entity_id)
        if light is None:
            foreign_leaves.append(entity_id)
            continue
        if not controller.is_enabled(entity_id):
            _LOGGER.debug("interceptor: %s passing through unchanged (adaptation disabled)", entity_id)
            foreign_leaves.append(entity_id)
            continue

        light_state = hass.states.get(entity_id)
        light_is_on = light_state is not None and light_state.state == STATE_ON
        if has_brightness or has_color:
            _LOGGER.debug(
                "interceptor: %s (multi-target) turn-on carries user attrs (brightness=%s color=%s) — marking manual before inject",
                entity_id,
                has_brightness,
                has_color,
            )
            light.mark_manual(brightness=has_brightness, color=has_color)

        if service == "toggle" and light_is_on:
            context = make_alx_context(
                hass,
                user_id=call.context.user_id,
                parent_id=call.context.id,
            )
            await hass.services.async_call(
                "light",
                "toggle",
                {"entity_id": entity_id},
                blocking=False,
                context=context,
            )
            continue

        patch = await compute_group_patch(controller, entity_id)
        if not controller.is_enabled(entity_id):
            _LOGGER.debug("interceptor: %s passing through unchanged (adaptation disabled during lookup)", entity_id)
            foreign_leaves.append(entity_id)
            continue
        merged_patch: dict[str, object] = dict(base_service_data)
        if patch is not None:
            merged_patch.update(patch)
        merged_patch.pop("transition", None)
        effective_transition = (
            user_transition
            if user_transition is not None
            else (controller.get_turn_on_transition(entity_id) if not light_is_on else None)
        )
        _log_turn_on_rewrite(
            entity_id,
            "multi-target",
            was_off=not light_is_on,
            patch=patch,
            transition=effective_transition,
            user_transition=user_transition,
        )
        light.cancel_inflight()
        task = hass.async_create_task(
            controller.light_controller.async_apply_turn_on_with_patch(
                entity_id,
                merged_patch,
                transition=effective_transition,
                was_off=not light_is_on,
                parent_context=call.context,
            )
        )
        light.set_inflight_task(task)
        try:
            await task
        except asyncio.CancelledError:
            continue
        light.record_applied(merged_patch)
        light.mark_transition(dt_util.utcnow(), effective_transition or 0, TRANSITION_SAFETY_MARGIN_S)

    for entity_id in foreign_leaves:
        child_data = dict(base_service_data)
        child_data["entity_id"] = entity_id
        await hass.services.async_call(
            "light",
            call.service,
            child_data,
            blocking=False,
            context=call.context,
        )

    return INTERCEPT_SUPPRESS


def _log_turn_on_rewrite(
    entity_id: str,
    target_kind: str,
    *,
    was_off: bool,
    patch: Mapping[str, object] | None,
    transition: float | None,
    user_transition: float | None,
) -> None:
    if not _LOGGER.isEnabledFor(logging.DEBUG):
        return
    transition_source = "none"
    if transition is not None:
        transition_source = "call" if user_transition is not None else "configured"
    _LOGGER.debug(
        "rewriting turn-on for %s (%s was_off=%s patch=%s transition=%s source=%s)",
        entity_id,
        target_kind,
        was_off,
        patch,
        transition,
        transition_source,
    )


async def _async_prepare_adjustment_passthrough(
    hass: HomeAssistant,
    controllers: object,
    owners: dict[str, str],
    entity_ids: list[str],
    adjustment: Mapping[str, object],
    transition: float | None,
    compute_patch: Callable[[Controller, str], Awaitable[dict[str, object] | None]],
) -> bool:
    has_brightness, has_color = _manual_attr_flags(adjustment)
    # Home Assistant's white-mode setting can also carry a brightness value.
    changes_brightness = has_brightness or "white" in adjustment
    adjusted_attrs = BRIGHTNESS_ATTRS if changes_brightness else frozenset()
    if has_color:
        adjusted_attrs |= COLOR_ATTRS

    checked: list[tuple[ManagedLight, State]] = []
    for entity_id in entity_ids:
        controller = _lookup_owner_controller(controllers, owners, entity_id)
        if controller is None:
            return False
        if not controller.is_enabled(entity_id):
            continue
        state = hass.states.get(entity_id)
        if state is None or state.state != STATE_ON:
            return False
        light = controller.get_light(entity_id)
        # Home Assistant fires the service event before running the interceptor.
        if (
            light is None
            or (has_brightness and not light.manual.brightness_manual)
            or (has_color and not light.manual.color_manual)
        ):
            return False
        if controller.light_controller.refresh_requires_rewrite(entity_id, adjustment, transition):
            return False
        patch = await compute_patch(controller, entity_id)
        if patch and any(
            attr in adjusted_attrs or state.attributes.get(attr) != value for attr, value in patch.items()
        ):
            return False
        checked.append((light, state))

    # Computing a patch can yield; only pass through if the checked states are still current.
    if any(hass.states.get(state.entity_id) is not state for _, state in checked):
        return False
    now = dt_util.utcnow()
    for light, _ in checked:
        light.cancel_inflight()
        light.invalidate_applied(brightness=changes_brightness, color=has_color)
        light.mark_transition(now, transition or 0, TRANSITION_SAFETY_MARGIN_S)
    return True


def _entity_ids_from_value(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [entity_id for entity_id in value if isinstance(entity_id, str)]
    return []


def _params_dict(data: Mapping[str, object]) -> Mapping[str, object]:
    params = data.get("params")
    if isinstance(params, Mapping):
        return params
    return {}


def _mutable_service_data(data: dict[str, object]) -> dict[str, object]:
    params = data.get("params")
    if isinstance(params, dict):
        return params
    return data


def _mutable_call_data(call: ServiceCall, data: Mapping[str, object]) -> dict[str, object]:
    mutable_data = dict(data)
    params = mutable_data.get("params")
    if isinstance(params, Mapping):
        mutable_data["params"] = dict(params)
    call.data = ReadOnlyDict(mutable_data)
    return mutable_data


def _manual_attr_flags(data: Mapping[str, object]) -> tuple[bool, bool]:
    combined_keys = set(data) | _params_dict(data).keys()
    return not BRIGHTNESS_ATTRS.isdisjoint(combined_keys), not COLOR_ATTRS.isdisjoint(combined_keys)


def _lookup_owner_controller(
    controllers: object,
    owners: dict[str, str],
    entity_id: str,
) -> Controller | None:
    owner_entry_id = owners.get(entity_id)
    if owner_entry_id is None or not isinstance(controllers, dict):
        return None
    controller = controllers.get(owner_entry_id)
    return controller if controller is not None else None


def _service_data_without_targets(data: Mapping[str, object]) -> dict[str, object]:
    child_data = {key: value for key, value in data.items() if key not in _INTERCEPT_TARGET_KEYS and key != "params"}
    child_data.update({key: value for key, value in _params_dict(data).items() if key not in _INTERCEPT_TARGET_KEYS})
    return child_data


def _user_transition_or_none(data: Mapping[str, object]) -> float | None:
    if "transition" in data:
        return _coerce_transition(data.get("transition"))
    params = data.get("params")
    if isinstance(params, dict) and "transition" in params:
        return _coerce_transition(params.get("transition"))
    return None


def _combined_user_data(data: Mapping[str, object]) -> dict[str, object]:
    combined: dict[str, object] = {k: v for k, v in data.items() if k != "params"}
    combined.update(_params_dict(data))
    return combined
