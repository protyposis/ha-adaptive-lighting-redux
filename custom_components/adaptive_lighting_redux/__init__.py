"""Adaptive Lighting Redux integration setup."""

from __future__ import annotations

import contextlib
import logging
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry, ConfigSubentry
from homeassistant.const import Platform
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.typing import ConfigType

from .config_flow import _friendly_title
from .const import (
    CONF_ADAPT_MODE,
    CONF_AUTO_SLEEP_MODE,
    CONF_CONTROLLER_NAME,
    CONF_DAYLIGHT_MAX,
    CONF_DAYLIGHT_MIN,
    CONF_EVENING_RAMP_MAX,
    CONF_EVENING_RAMP_MIN,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_LIGHTS,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_MORNING_RAMP_MAX,
    CONF_MORNING_RAMP_MIN,
    CONF_OVERRIDE_ADAPT_MODE,
    CONF_OVERRIDE_MAX_BRIGHTNESS,
    CONF_OVERRIDE_MAX_COLOR_TEMP,
    CONF_OVERRIDE_MIN_BRIGHTNESS,
    CONF_OVERRIDE_MIN_COLOR_TEMP,
    CONF_OVERRIDE_TURN_ON_TRANSITION,
    CONF_ROOM_COLOR_NORMALIZATION,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SLEEP_TIME,
    CONF_SLEEP_TRANSITION,
    CONF_SUNRISE_EVENT,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_EVENT,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    CONF_TURN_ON_TRANSITION,
    CONF_WAKE_TIME,
    CONF_WORKAROUND,
    DEFAULT_ADAPT_MODE,
    DEFAULT_AUTO_SLEEP_MODE,
    DEFAULT_DAYLIGHT_MAX,
    DEFAULT_DAYLIGHT_MIN,
    DEFAULT_EVENING_RAMP_MAX,
    DEFAULT_EVENING_RAMP_MIN,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
    DEFAULT_MORNING_RAMP_MAX,
    DEFAULT_MORNING_RAMP_MIN,
    DEFAULT_OFFSET_MINUTES,
    DEFAULT_ROOM_COLOR_NORMALIZATION,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_SLEEP_TRANSITION,
    DEFAULT_SUNRISE_EVENT,
    DEFAULT_SUNSET_EVENT,
    DEFAULT_TRANSITION,
    DOMAIN,
    ENTRY_TYPE_SIMULATED,
    OFFSET_MAX_MINUTES,
    OFFSET_MIN_MINUTES,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    SunEventId,
    WorkaroundType,
)
from .device_helpers import get_controller_device
from .discovery import async_register_discovery
from .dispatcher import ControllerConfigUpdated
from .group_expansion import is_light_group
from .horizon import HorizonError
from .horizon_cache import get_horizon_cache
from .interceptor import (
    ensure_global_state,
    install_global_interceptor,
    install_global_service_call_dispatcher,
    uninstall_global_interceptor,
    uninstall_global_service_call_dispatcher,
)
from .migrations import async_apply_migrations
from .repairs import async_check_entry as async_check_repairs_entry
from .repairs import async_register_entry_listener as async_register_repairs_listener
from .services import async_register_services
from .simulated_light import _DEVICE_SCHEMA, CONF_SIMULATED_DEVICES, CONF_SIMULATED_LIGHTS

if TYPE_CHECKING:
    from .controller import Controller

_LOGGER = logging.getLogger(__name__)

type AdaptiveLightingConfigEntry = ConfigEntry

_LIGHT_YAML_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_LIGHT_ENTITY_ID): cv.entity_id,
        probatio.Optional(CONF_WORKAROUND, default=WorkaroundType.AUTO): probatio.In([e.value for e in WorkaroundType]),
        probatio.Optional(CONF_OVERRIDE_MIN_COLOR_TEMP): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1000, max=10000)
        ),
        probatio.Optional(CONF_OVERRIDE_MAX_COLOR_TEMP): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1000, max=10000)
        ),
        probatio.Optional(CONF_OVERRIDE_MIN_BRIGHTNESS): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1, max=100)
        ),
        probatio.Optional(CONF_OVERRIDE_MAX_BRIGHTNESS): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1, max=100)
        ),
        probatio.Optional(CONF_OVERRIDE_ADAPT_MODE): probatio.In([e.value for e in AdaptMode]),
        probatio.Optional(CONF_OVERRIDE_TURN_ON_TRANSITION): probatio.All(
            probatio.Coerce(float), probatio.Range(min=0, max=100)
        ),
    }
)

_CONTROLLER_YAML_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_CONTROLLER_NAME): cv.string,
        probatio.Optional(CONF_ROOM_COLOR_NORMALIZATION, default=DEFAULT_ROOM_COLOR_NORMALIZATION): cv.boolean,
        probatio.Optional(CONF_SUNRISE_EVENT, default=DEFAULT_SUNRISE_EVENT.value): probatio.In(
            [e.value for e in SunEventId]
        ),
        probatio.Optional(CONF_SUNSET_EVENT, default=DEFAULT_SUNSET_EVENT.value): probatio.In(
            [e.value for e in SunEventId]
        ),
        probatio.Optional(CONF_MIN_COLOR_TEMP, default=DEFAULT_MIN_COLOR_TEMP): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1000, max=10000)
        ),
        probatio.Optional(CONF_MAX_COLOR_TEMP, default=DEFAULT_MAX_COLOR_TEMP): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1000, max=10000)
        ),
        probatio.Optional(CONF_MIN_BRIGHTNESS, default=DEFAULT_MIN_BRIGHTNESS): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1, max=100)
        ),
        probatio.Optional(CONF_MAX_BRIGHTNESS, default=DEFAULT_MAX_BRIGHTNESS): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1, max=100)
        ),
        probatio.Optional(CONF_SUNRISE_OFFSET_MINUTES, default=DEFAULT_OFFSET_MINUTES): probatio.All(
            probatio.Coerce(int), probatio.Range(min=OFFSET_MIN_MINUTES, max=OFFSET_MAX_MINUTES)
        ),
        probatio.Optional(CONF_SUNSET_OFFSET_MINUTES, default=DEFAULT_OFFSET_MINUTES): probatio.All(
            probatio.Coerce(int), probatio.Range(min=OFFSET_MIN_MINUTES, max=OFFSET_MAX_MINUTES)
        ),
        probatio.Optional(CONF_SLEEP_COLOR_TEMP, default=DEFAULT_SLEEP_COLOR_TEMP): probatio.All(
            probatio.Coerce(int), probatio.Range(min=500, max=5000)
        ),
        probatio.Optional(CONF_SLEEP_BRIGHTNESS, default=DEFAULT_SLEEP_BRIGHTNESS): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1, max=100)
        ),
        probatio.Optional(CONF_WAKE_TIME): cv.time,
        probatio.Optional(CONF_SLEEP_TIME): cv.time,
        probatio.Optional(CONF_TRANSITION, default=DEFAULT_TRANSITION): probatio.All(
            probatio.Coerce(int), probatio.Range(min=0, max=300)
        ),
        probatio.Optional(CONF_TURN_ON_TRANSITION): probatio.All(
            probatio.Coerce(float), probatio.Range(min=0, max=100)
        ),
        probatio.Optional(CONF_SLEEP_TRANSITION, default=DEFAULT_SLEEP_TRANSITION): probatio.All(
            probatio.Coerce(int), probatio.Range(min=0, max=300)
        ),
        probatio.Optional(CONF_AUTO_SLEEP_MODE, default=DEFAULT_AUTO_SLEEP_MODE): cv.boolean,
        probatio.Optional(CONF_INTERVAL, default=DEFAULT_INTERVAL): probatio.All(
            probatio.Coerce(int), probatio.Range(min=10, max=3600)
        ),
        probatio.Optional(CONF_ADAPT_MODE, default=DEFAULT_ADAPT_MODE): probatio.In([e.value for e in AdaptMode]),
        probatio.Optional(CONF_DAYLIGHT_MIN, default=DEFAULT_DAYLIGHT_MIN): probatio.All(
            cv.time_period,
            lambda td: td.total_seconds() / 60,
            probatio.Range(min=0, max=1440),
        ),
        probatio.Optional(CONF_DAYLIGHT_MAX, default=DEFAULT_DAYLIGHT_MAX): probatio.All(
            cv.time_period,
            lambda td: td.total_seconds() / 60,
            probatio.Range(min=0, max=1440),
        ),
        probatio.Optional(CONF_MORNING_RAMP_MIN, default=DEFAULT_MORNING_RAMP_MIN): probatio.All(
            cv.time_period,
            lambda td: td.total_seconds() / 60,
            probatio.Range(min=0, max=720),
        ),
        probatio.Optional(CONF_MORNING_RAMP_MAX, default=DEFAULT_MORNING_RAMP_MAX): probatio.All(
            cv.time_period,
            lambda td: td.total_seconds() / 60,
            probatio.Range(min=0, max=720),
        ),
        probatio.Optional(CONF_EVENING_RAMP_MIN, default=DEFAULT_EVENING_RAMP_MIN): probatio.All(
            cv.time_period,
            lambda td: td.total_seconds() / 60,
            probatio.Range(min=0, max=720),
        ),
        probatio.Optional(CONF_EVENING_RAMP_MAX, default=DEFAULT_EVENING_RAMP_MAX): probatio.All(
            cv.time_period,
            lambda td: td.total_seconds() / 60,
            probatio.Range(min=0, max=720),
        ),
        probatio.Optional(CONF_LIGHTS, default=list): probatio.All(cv.ensure_list, [_LIGHT_YAML_SCHEMA]),
    }
)

_DOMAIN_YAML_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_LIGHTS, default=list): probatio.All(cv.ensure_list, [_CONTROLLER_YAML_SCHEMA]),
        probatio.Optional("development", default=dict): probatio.Schema(
            {
                probatio.Optional(CONF_SIMULATED_LIGHTS, default=False): cv.boolean,
                probatio.Optional(CONF_SIMULATED_DEVICES): probatio.All(cv.ensure_list, [_DEVICE_SCHEMA]),
            }
        ),
    }
)

CONFIG_SCHEMA = probatio.Schema(
    {
        DOMAIN: probatio.Any(
            probatio.All(cv.ensure_list, [_CONTROLLER_YAML_SCHEMA]),
            _DOMAIN_YAML_SCHEMA,
        )
    },
    extra=probatio.ALLOW_EXTRA,
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    await async_register_services(hass)
    async_register_discovery(hass)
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
        else:
            for entry in existing:
                current = entry.data.get(CONF_SIMULATED_DEVICES)
                if current != sim_devices:
                    new_data: dict[str, Any] = {k: v for k, v in entry.data.items() if k != CONF_SIMULATED_DEVICES}
                    if sim_devices:
                        new_data[CONF_SIMULATED_DEVICES] = sim_devices
                    hass.config_entries.async_update_entry(entry, data=new_data)
                    hass.config_entries.async_schedule_reload(entry.entry_id)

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


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await async_apply_migrations(hass, entry)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    from .controller import Controller

    if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
        from .simulated_light import async_integration_setup_entry as sim_setup

        return await sim_setup(hass, entry)

    ensure_global_state(hass)
    await install_global_interceptor(hass)
    install_global_service_call_dispatcher(hass)
    _async_schedule_horizon_preload(hass)
    controller = Controller(hass, entry)
    entry.runtime_data = controller
    try:
        await controller.async_setup()
        entry.async_on_unload(entry.add_update_listener(async_update_listener))

        await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR, Platform.SWITCH])

        await controller.async_setup_post_platforms()

        for subentry in entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_TYPE_LIGHT:
                entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
                if entity_id:
                    _async_update_subentry_title(hass, entry, subentry, entity_id)

        yaml_lights: list[dict[str, Any]] = list(entry.data.get(CONF_LIGHTS, []))
        if yaml_lights:
            hass.async_create_task(_async_reconcile_yaml_lights(hass, entry, yaml_lights))

        async_register_repairs_listener(hass, entry)

        return True
    except Exception:
        with contextlib.suppress(Exception):
            await controller.async_unload()
        await uninstall_global_service_call_dispatcher(hass)
        await uninstall_global_interceptor(hass)
        raise


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
        return await hass.config_entries.async_unload_platforms(entry, [Platform.LIGHT])

    await hass.config_entries.async_unload_platforms(entry, [Platform.SENSOR, Platform.SWITCH])
    controller = entry.runtime_data
    try:
        await controller.async_unload()
    finally:
        await uninstall_global_service_call_dispatcher(hass)
        await uninstall_global_interceptor(hass)
    return True


async def async_remove_entry(_hass: HomeAssistant, entry: ConfigEntry) -> None:
    if hasattr(entry, "runtime_data"):
        await entry.runtime_data.async_unload()


async def async_remove_config_subentry(
    _hass: HomeAssistant,
    _entry: ConfigEntry,
    _subentry: ConfigSubentry,
) -> None:
    pass


@callback
def _async_schedule_horizon_preload(hass: HomeAssistant) -> None:
    latitude = hass.config.latitude
    longitude = hass.config.longitude
    if latitude is None or longitude is None:
        return
    cache = get_horizon_cache(hass)

    async def _preload() -> None:
        try:
            await cache.async_get_horizon(latitude, longitude)
        except HorizonError as err:
            _LOGGER.debug("PVGIS horizon preload failed: %s", err)

    hass.async_create_background_task(_preload(), "adaptive_lighting_redux_horizon_preload")


async def async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    device_reg = dr.async_get(hass)
    device = get_controller_device(device_reg, entry.entry_id)
    if device is not None:
        device_reg.async_update_device(device.id, name=entry.title)
    controller = entry.runtime_data
    await _async_sync_light_subentries(controller, entry)
    controller.dispatcher.dispatch(ControllerConfigUpdated())
    async_check_repairs_entry(hass, entry)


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
def _async_add_subentry_entities(controller: Controller, subentry: ConfigSubentry) -> None:
    controller.notify_new_subentry(subentry)


async def _async_sync_light_subentries(controller: Controller, entry: ConfigEntry) -> None:
    current_subentries: dict[str, Any] = {}
    for subentry in entry.subentries.values():
        if getattr(subentry, "subentry_type", None) != SUBENTRY_TYPE_LIGHT:
            continue
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
        if entity_id:
            current_subentries[entity_id] = subentry

    managed_entity_ids = set(controller.managed_entity_ids)
    current_entity_ids = set(current_subentries)

    for entity_id in managed_entity_ids - current_entity_ids:
        await controller.async_remove_light(entity_id)

    for entity_id in current_entity_ids - managed_entity_ids:
        subentry = current_subentries[entity_id]
        await controller.async_add_light(subentry)
        _async_add_subentry_entities(controller, subentry)

    for entity_id in current_entity_ids & managed_entity_ids:
        await controller.async_update_light(current_subentries[entity_id])
