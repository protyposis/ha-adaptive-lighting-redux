"""Adaptive Lighting Redux integration setup."""

# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false
from __future__ import annotations

import contextlib
import logging
from collections.abc import Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry, ConfigSubentry
from homeassistant.const import ATTR_ENTITY_ID, STATE_ON, Platform
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, ServiceCall, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.typing import ConfigType

from .config_flow import _friendly_title
from .const import (
    AL_CONTEXT_ID_PREFIX,
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_CONTROLLER_NAME,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_LIGHTS,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_OVERRIDE_ADAPT_MODE,
    CONF_OVERRIDE_MAX_BRIGHTNESS,
    CONF_OVERRIDE_MAX_COLOR_TEMP,
    CONF_OVERRIDE_MIN_BRIGHTNESS,
    CONF_OVERRIDE_MIN_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_OFFSET,
    CONF_SUNRISE_TIME,
    CONF_SUNSET_OFFSET,
    CONF_SUNSET_TIME,
    CONF_TRANSITION,
    CONF_WORKAROUND,
    DEFAULT_ADAPT_MODE,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_SUNRISE_OFFSET,
    DEFAULT_SUNSET_OFFSET,
    DEFAULT_TRANSITION,
    DOMAIN,
    ENTRY_TYPE_SIMULATED,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    BrightnessMode,
    WorkaroundType,
)
from .group_expansion import extract_target_entity_ids, is_light_group
from .hass_utils import INTERCEPT_PASS, INTERCEPT_SUPPRESS, InterceptResult, setup_service_call_interceptor
from .light_controller import _make_al_context
from .simulated_light import _DEVICE_SCHEMA, CONF_SIMULATED_DEVICES, CONF_SIMULATED_LIGHTS

if TYPE_CHECKING:
    from .coordinator import AdaptiveLightingCoordinator

_LOGGER = logging.getLogger(__name__)

type AdaptiveLightingConfigEntry = ConfigEntry

_INTERCEPT_TARGET_KEYS = {"entity_id", "area_id", "device_id", "label_id", "floor_id"}
_COLOR_ATTRS = {
    "color_temp",
    "color_temp_kelvin",
    "color_name",
    "hs_color",
    "hue_color",
    "kelvin",
    "rgb_color",
    "rgbw_color",
    "rgbww_color",
    "xy_color",
}

_LIGHT_YAML_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_LIGHT_ENTITY_ID): cv.entity_id,
        vol.Optional(CONF_WORKAROUND, default=WorkaroundType.NONE): vol.In([e.value for e in WorkaroundType]),
        vol.Optional(CONF_OVERRIDE_MIN_COLOR_TEMP): vol.All(vol.Coerce(int), vol.Range(min=1000, max=10000)),
        vol.Optional(CONF_OVERRIDE_MAX_COLOR_TEMP): vol.All(vol.Coerce(int), vol.Range(min=1000, max=10000)),
        vol.Optional(CONF_OVERRIDE_MIN_BRIGHTNESS): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
        vol.Optional(CONF_OVERRIDE_MAX_BRIGHTNESS): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
        vol.Optional(CONF_OVERRIDE_ADAPT_MODE): vol.In([e.value for e in AdaptMode]),
    }
)

_CONTROLLER_YAML_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CONTROLLER_NAME): cv.string,
        vol.Optional(CONF_MIN_COLOR_TEMP, default=DEFAULT_MIN_COLOR_TEMP): vol.All(
            vol.Coerce(int), vol.Range(min=1000, max=10000)
        ),
        vol.Optional(CONF_MAX_COLOR_TEMP, default=DEFAULT_MAX_COLOR_TEMP): vol.All(
            vol.Coerce(int), vol.Range(min=1000, max=10000)
        ),
        vol.Optional(CONF_MIN_BRIGHTNESS, default=DEFAULT_MIN_BRIGHTNESS): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=100)
        ),
        vol.Optional(CONF_MAX_BRIGHTNESS, default=DEFAULT_MAX_BRIGHTNESS): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=100)
        ),
        vol.Optional(CONF_BRIGHTNESS_MODE, default=BrightnessMode.DEFAULT): vol.In([e.value for e in BrightnessMode]),
        vol.Optional(CONF_SUNRISE_OFFSET, default=DEFAULT_SUNRISE_OFFSET): vol.All(
            vol.Coerce(int), vol.Range(min=-120, max=120)
        ),
        vol.Optional(CONF_SUNSET_OFFSET, default=DEFAULT_SUNSET_OFFSET): vol.All(
            vol.Coerce(int), vol.Range(min=-120, max=120)
        ),
        vol.Optional(CONF_SUNRISE_TIME): cv.string,
        vol.Optional(CONF_SUNSET_TIME): cv.string,
        vol.Optional(CONF_SLEEP_COLOR_TEMP, default=DEFAULT_SLEEP_COLOR_TEMP): vol.All(
            vol.Coerce(int), vol.Range(min=500, max=5000)
        ),
        vol.Optional(CONF_SLEEP_BRIGHTNESS, default=DEFAULT_SLEEP_BRIGHTNESS): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=100)
        ),
        vol.Optional(CONF_TRANSITION, default=DEFAULT_TRANSITION): vol.All(vol.Coerce(int), vol.Range(min=0, max=300)),
        vol.Optional(CONF_INTERVAL, default=DEFAULT_INTERVAL): vol.All(vol.Coerce(int), vol.Range(min=10, max=3600)),
        vol.Optional(CONF_ADAPT_MODE, default=DEFAULT_ADAPT_MODE): vol.In([e.value for e in AdaptMode]),
        vol.Optional(CONF_LIGHTS, default=list): vol.All(cv.ensure_list, [_LIGHT_YAML_SCHEMA]),
    }
)

_DOMAIN_YAML_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_LIGHTS, default=list): vol.All(cv.ensure_list, [_CONTROLLER_YAML_SCHEMA]),
        vol.Optional("development", default=dict): vol.Schema(
            {
                vol.Optional(CONF_SIMULATED_LIGHTS, default=False): cv.boolean,
                vol.Optional(CONF_SIMULATED_DEVICES): vol.All(cv.ensure_list, [_DEVICE_SCHEMA]),
            }
        ),
    }
)

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Any(
            vol.All(cv.ensure_list, [_CONTROLLER_YAML_SCHEMA]),
            _DOMAIN_YAML_SCHEMA,
        )
    },
    extra=vol.ALLOW_EXTRA,
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    raw = config.get(DOMAIN, [])
    if isinstance(raw, list):
        controllers = raw
        simulated = False
        sim_devices: list[dict[str, Any]] = []
    else:
        controllers = raw.get(CONF_LIGHTS, [])
        dev = raw.get("development", {})
        simulated = dev.get(CONF_SIMULATED_LIGHTS, False)
        sim_devices = dev.get(CONF_SIMULATED_DEVICES, [])

    for controller in controllers:
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN,
                context={"source": SOURCE_IMPORT},
                data=dict(controller),
            )
        )

    if simulated:
        existing = [
            e for e in hass.config_entries.async_entries(DOMAIN) if e.data.get("entry_type") == ENTRY_TYPE_SIMULATED
        ]
        if not existing:
            entry_data: dict[str, Any] = {"entry_type": ENTRY_TYPE_SIMULATED}
            if sim_devices:
                entry_data[CONF_SIMULATED_DEVICES] = sim_devices
            hass.async_create_task(
                hass.config_entries.flow.async_init(
                    DOMAIN,
                    context={"source": SOURCE_IMPORT},
                    data=entry_data,
                )
            )

    return True


@callback
def _async_update_subentry_title(
    hass: HomeAssistant,
    entry: ConfigEntry,
    subentry: ConfigSubentry,
    entity_id: str,
) -> None:
    title = _friendly_title(hass, entity_id)
    if title != entity_id:
        hass.config_entries.async_update_subentry(entry, subentry, title=title)
        return

    @callback
    def _on_state_change(_event: Event[EventStateChangedData]) -> None:
        cancel()
        updated_title = _friendly_title(hass, entity_id)
        hass.config_entries.async_update_subentry(entry, subentry, title=updated_title)

    cancel = async_track_state_change_event(hass, [entity_id], _on_state_change)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    from .coordinator import AdaptiveLightingCoordinator

    if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
        from .simulated_light import async_integration_setup_entry as sim_setup

        return await sim_setup(hass, entry)

    _ensure_global_state(hass)
    await _async_install_global_interceptor(hass)
    coordinator = AdaptiveLightingCoordinator(hass, entry)
    entry.runtime_data = coordinator
    try:
        await coordinator.async_setup()
        entry.async_on_unload(entry.add_update_listener(async_update_listener))

        await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR, Platform.SWITCH])

        for subentry in entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_TYPE_LIGHT:
                entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
                if entity_id:
                    _async_update_subentry_title(hass, entry, subentry, entity_id)

        yaml_lights: list[dict[str, Any]] = list(entry.data.get(CONF_LIGHTS, []))
        if yaml_lights:
            hass.async_create_task(_async_reconcile_yaml_lights(hass, entry, yaml_lights))

        return True
    except Exception:
        with contextlib.suppress(Exception):
            await coordinator.async_unload()
        await _async_uninstall_global_interceptor(hass)
        raise


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await hass.config_entries.async_unload_platforms(entry, [Platform.SENSOR, Platform.SWITCH])
    coordinator = entry.runtime_data
    try:
        await coordinator.async_unload()
    finally:
        if entry.data.get("entry_type") != ENTRY_TYPE_SIMULATED:
            await _async_uninstall_global_interceptor(hass)
    return True


def _ensure_global_state(hass: HomeAssistant) -> None:
    """Idempotently initialize hass.data[DOMAIN] containers."""
    store = hass.data.setdefault(DOMAIN, {})
    store.setdefault("light_owners", {})
    store.setdefault("interceptor_refcount", 0)
    store.setdefault("interceptor_unsubs", None)
    store.setdefault("al_context_counter", 0)


async def _async_install_global_interceptor(hass: HomeAssistant) -> None:
    """Register the single global light.turn_on + light.toggle interceptor."""
    _ensure_global_state(hass)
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


async def _async_uninstall_global_interceptor(hass: HomeAssistant) -> None:
    """Unregister the global interceptor when the last entry unloads."""
    _ensure_global_state(hass)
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


async def _async_intercept_light_service(
    hass: HomeAssistant,
    service: str,
    call: ServiceCall,
    data: dict[str, object],
) -> InterceptResult:
    """Globally intercept light.turn_on and light.toggle calls."""
    context_id = call.context.id if call.context else ""
    if context_id.startswith(AL_CONTEXT_ID_PREFIX):
        return INTERCEPT_PASS

    targets = extract_target_entity_ids(hass, data)
    _ensure_global_state(hass)
    store = hass.data[DOMAIN]
    owners: dict[str, str] = store["light_owners"]
    al_managed_leaves = [entity_id for entity_id in targets if entity_id in owners]
    foreign_leaves = [entity_id for entity_id in targets if entity_id not in owners]
    was_group_call = any(
        is_light_group(hass, entity_id) for entity_id in _entity_ids_from_value(call.data.get(ATTR_ENTITY_ID))
    )
    has_target_selector = any(key in call.data for key in _INTERCEPT_TARGET_KEYS - {ATTR_ENTITY_ID})

    if not al_managed_leaves and not was_group_call:
        return INTERCEPT_PASS

    if len(al_managed_leaves) == 1 and len(targets) == 1 and not was_group_call and not has_target_selector:
        if service == "toggle":
            return INTERCEPT_PASS

        coordinators = store.get("coordinators", {})
        entity_id = al_managed_leaves[0]
        coordinator = _lookup_owner_coordinator(coordinators, owners, entity_id)
        if coordinator is None:
            return INTERCEPT_PASS

        light = coordinator.get_light(entity_id)
        if light is None:
            return INTERCEPT_PASS

        light_state = hass.states.get(entity_id)
        if light_state is not None and light_state.state == STATE_ON:
            return INTERCEPT_PASS

        has_brightness, has_color = _manual_attr_flags(data)
        light.reset_manual()
        if has_brightness or has_color:
            light.mark_manual(brightness=has_brightness, color=has_color)

        if light.capabilities is None:
            await light.async_fetch_capabilities(hass)

        patch = await coordinator.async_compute_adaptive_patch(entity_id)
        if patch is None:
            return INTERCEPT_PASS

        params = _mutable_service_data(data)
        params.update(patch)
        params["transition"] = 0
        return INTERCEPT_PASS

    coordinators = store.get("coordinators", {})
    base_service_data = _service_data_without_targets(data)
    has_brightness, has_color = _manual_attr_flags(data)

    for entity_id in al_managed_leaves:
        owner_entry_id = owners.get(entity_id)
        if owner_entry_id is None or not isinstance(coordinators, dict):
            foreign_leaves.append(entity_id)
            continue
        coordinator = coordinators.get(owner_entry_id)
        if coordinator is None:
            foreign_leaves.append(entity_id)
            continue

        light = coordinator.get_light(entity_id)
        if light is None:
            foreign_leaves.append(entity_id)
            continue

        light_state = hass.states.get(entity_id)
        light_is_on = light_state is not None and light_state.state == STATE_ON
        if not light_is_on:
            light.reset_manual()
        if has_brightness or has_color:
            light.mark_manual(brightness=has_brightness, color=has_color)

        al_context = _make_al_context(
            hass,
            user_id=call.context.user_id,
            parent_id=call.context.id,
        )

        if service == "toggle" and light_is_on:
            await hass.services.async_call(
                "light",
                "toggle",
                {"entity_id": entity_id},
                blocking=False,
                context=al_context,
            )
            continue

        patch = await coordinator.async_compute_adaptive_patch(entity_id)
        child_data = dict(base_service_data)
        child_data["entity_id"] = entity_id
        if patch is not None:
            child_data.update(patch)
        child_data["transition"] = 0
        await hass.services.async_call(
            "light",
            "turn_on",
            child_data,
            blocking=False,
            context=al_context,
        )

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


async def async_remove_entry(_hass: HomeAssistant, entry: ConfigEntry) -> None:
    if hasattr(entry, "runtime_data"):
        await entry.runtime_data.async_unload()


async def async_remove_config_subentry(
    _hass: HomeAssistant,
    _entry: ConfigEntry,
    _subentry: ConfigSubentry,
) -> None:
    pass


async def async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    device_reg = dr.async_get(hass)
    device = device_reg.async_get_device(identifiers={(entry.domain, entry.entry_id)})
    if device is not None:
        device_reg.async_update_device(device.id, name=f"{entry.title} Light Adaptation Controller")
    coordinator = entry.runtime_data
    await _async_sync_light_subentries(coordinator, entry)


async def _async_reconcile_yaml_lights(
    hass: HomeAssistant,
    entry: ConfigEntry,
    yaml_lights: list[dict[str, Any]],
) -> None:
    yaml_by_id = {light[CONF_LIGHT_ENTITY_ID]: light for light in yaml_lights}

    existing_by_id: dict[str, Any] = {}
    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            continue
        eid = subentry.data.get(CONF_LIGHT_ENTITY_ID)
        if eid:
            existing_by_id[eid] = subentry

    for eid, light_cfg in yaml_by_id.items():
        if eid not in existing_by_id:
            if is_light_group(hass, eid):
                _LOGGER.warning("Refusing to attach light group %s to controller %s", eid, entry.title)
                continue
            hass.config_entries.async_add_subentry(
                entry,
                ConfigSubentry(
                    data=MappingProxyType(light_cfg),
                    subentry_type=SUBENTRY_TYPE_LIGHT,
                    title=_friendly_title(hass, eid),
                    unique_id=None,
                ),
            )

    for eid, subentry in existing_by_id.items():
        if eid not in yaml_by_id:
            hass.config_entries.async_remove_subentry(entry, subentry.subentry_id)


@callback
def _async_add_subentry_entities(coordinator: AdaptiveLightingCoordinator, subentry: ConfigSubentry) -> None:
    coordinator.notify_new_subentry(subentry)


async def _async_sync_light_subentries(coordinator: AdaptiveLightingCoordinator, entry: ConfigEntry) -> None:
    current_subentries: dict[str, Any] = {}
    for subentry in entry.subentries.values():
        if getattr(subentry, "subentry_type", None) != SUBENTRY_TYPE_LIGHT:
            continue
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
        if entity_id:
            current_subentries[entity_id] = subentry

    managed_entity_ids = set(coordinator.managed_entity_ids)
    current_entity_ids = set(current_subentries)

    for entity_id in managed_entity_ids - current_entity_ids:
        await coordinator.async_remove_light(entity_id)

    for entity_id in current_entity_ids - managed_entity_ids:
        subentry = current_subentries[entity_id]
        await coordinator.async_add_light(subentry)
        _async_add_subentry_entities(coordinator, subentry)


def _entity_ids_from_value(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [entity_id for entity_id in value if isinstance(entity_id, str)]
    return []


def _params_dict(data: Mapping[str, object]) -> dict[str, object]:
    params = data.get("params")
    if isinstance(params, dict):
        return params
    return {}


def _mutable_service_data(data: dict[str, object]) -> dict[str, object]:
    params = data.get("params")
    if isinstance(params, dict):
        return params
    return data


def _manual_attr_flags(data: Mapping[str, object]) -> tuple[bool, bool]:
    params = _params_dict(data)
    combined_keys = set(data) | set(params)
    return (
        "brightness" in combined_keys or "brightness_pct" in combined_keys,
        any(attr in combined_keys for attr in _COLOR_ATTRS),
    )


def _lookup_owner_coordinator(
    coordinators: object,
    owners: dict[str, str],
    entity_id: str,
) -> AdaptiveLightingCoordinator | None:
    owner_entry_id = owners.get(entity_id)
    if owner_entry_id is None or not isinstance(coordinators, dict):
        return None
    coordinator = coordinators.get(owner_entry_id)
    return coordinator if coordinator is not None else None


def _service_data_without_targets(data: Mapping[str, object]) -> dict[str, object]:
    child_data = {key: value for key, value in data.items() if key not in _INTERCEPT_TARGET_KEYS and key != "params"}
    child_data.update({key: value for key, value in _params_dict(data).items() if key not in _INTERCEPT_TARGET_KEYS})
    return child_data
