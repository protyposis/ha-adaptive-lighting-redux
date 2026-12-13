"""Service handlers for Adaptive Lighting."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from pathlib import Path
from typing import TYPE_CHECKING, Never

import probatio
from homeassistant.components.switch.const import DATA_COMPONENT as SWITCH_COMPONENT
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_set_service_schema
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict

from .clock import DEFAULT_PLAYBACK_FREQUENCY, PlaybackClock
from .const import _UNSET, DOMAIN, SERVICE_PREVIEW, SERVICE_SET_MANUAL_CONTROL, SERVICE_SET_SCHEDULE
from .group_expansion import expand_light_groups
from .switch import ControllerSwitch

if TYPE_CHECKING:
    from .controller import Controller

_CONTROLLERS = "controllers"
_MAX_PREVIEW_DURATION = 300

_LIGHT_TARGET_FIELDS = {
    probatio.Optional("entity_id"): probatio.All(cv.ensure_list, [cv.entity_id]),
    probatio.Optional("controller_id"): probatio.All(cv.ensure_list, [cv.string]),
}

_SET_MANUAL_CONTROL_SCHEMA = probatio.Schema(
    {
        **_LIGHT_TARGET_FIELDS,
        probatio.Required("manual_control"): cv.boolean,
    }
)

_PREVIEW_FIELDS = {
    **_LIGHT_TARGET_FIELDS,
    probatio.Optional("start_time", default=time.min): cv.time,
    probatio.Optional("end_time"): cv.time,
    probatio.Optional("date"): cv.date,
    probatio.Optional("duration"): probatio.Coerce(float),
}

_DEBUG_PREVIEW_FIELDS = {
    "debug_playback_frequency": (
        "Debug: Playback update frequency",
        "Development mode only. Target frames per real second. Defaults to 0.5 Hz.",
        0.25,
        4.0,
        "Hz",
    ),
    "debug_playback_transition": (
        "Debug: Playback transition duration",
        "Development mode only. Requested fade after the first frame. Defaults to 1 second.",
        0.0,
        5.0,
        "s",
    ),
}

_SET_SCHEDULE_SCHEMA = probatio.Schema(
    {
        probatio.Required("entity_id"): probatio.All(cv.ensure_list, [cv.entity_id]),
        probatio.Optional("wake_time"): probatio.Any(None, cv.time),
        probatio.Optional("sleep_time"): probatio.Any(None, cv.time),
        probatio.Optional("auto_sleep_mode"): probatio.Any(None, cv.boolean),
        probatio.Optional("permanent", default=False): cv.boolean,
    }
)


def async_add_controller(hass: HomeAssistant, controller: Controller) -> None:
    """Add a controller to the service registry."""
    store = hass.data.setdefault(DOMAIN, {})
    controllers: dict[str, Controller] = store.setdefault(_CONTROLLERS, {})
    controllers[controller.entry_id] = controller


async def async_register_services(hass: HomeAssistant, *, debug_preview: bool = False) -> None:
    """Register domain services. Safe to call multiple times."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL):
        return

    preview_fields = dict(_PREVIEW_FIELDS)
    preview_description = None
    if debug_preview:
        descriptions = await hass.async_add_executor_job(load_yaml_dict, Path(__file__).with_name("services.yaml"))
        if hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL):
            return
        preview_description = descriptions[SERVICE_PREVIEW]
        for key, (name, description, minimum, maximum, unit) in _DEBUG_PREVIEW_FIELDS.items():
            preview_fields[probatio.Optional(key)] = probatio.All(
                probatio.Coerce(float), probatio.Range(min=minimum, max=maximum)
            )
            preview_description["fields"][key] = {
                "name": name,
                "description": description,
                "selector": {
                    "number": {
                        "min": minimum,
                        "max": maximum,
                        "step": "any",
                        "unit_of_measurement": unit,
                        "mode": "box",
                    }
                },
            }

    store = hass.data.setdefault(DOMAIN, {})
    preview_setup_lock = asyncio.Lock()
    active_clock: PlaybackClock | None = None
    preview_controllers: tuple[Controller, ...] = ()
    preview_timer: asyncio.TimerHandle | None = None

    @callback
    def cancel_preview_timer(_event: Event[Mapping[str, Never]]) -> None:
        if preview_timer is not None:
            preview_timer.cancel()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, cancel_preview_timer)

    @callback
    def update_preview(clock: PlaybackClock, transition: float, *, first: bool = False) -> None:
        nonlocal active_clock, preview_controllers, preview_timer
        if active_clock is not clock:
            return
        preview_timer = None
        now = hass.loop.time()
        expired = now >= clock.expires_at
        running = False
        for controller in preview_controllers:
            targets = controller.clock_targets(clock)
            if not targets:
                continue
            if expired:
                entity_ids = list(targets)
                controller.clear_clock_override()
                hass.async_create_task(controller.async_refresh(entity_ids, transition_override=0))
            else:
                running = True
                if first or clock.end is not None:
                    controller.queue_tick(dt_util.utcnow(), clock, transition_override=0 if first else transition)
        if running:
            _, deadline = clock.frame(now)
            preview_timer = hass.loop.call_at(deadline, update_preview, clock, transition)
        else:
            active_clock = None
            preview_controllers = ()

    async def async_handle_set_manual_control(call: ServiceCall) -> None:
        manual_control = bool(call.data["manual_control"])
        for controller, entity_ids in _resolve_light_targets(hass, store, call):
            await controller.async_set_manual_control(entity_ids, manual_control)

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        async_handle_set_manual_control,
        schema=_SET_MANUAL_CONTROL_SCHEMA,
    )

    async def async_handle_preview(call: ServiceCall) -> None:
        nonlocal active_clock, preview_controllers
        start_time: time = call.data["start_time"]
        end_time: time | None = call.data.get("end_time")
        duration: float = call.data.get("duration", 30)
        if not 1 <= duration <= _MAX_PREVIEW_DURATION:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="preview_duration_invalid")
        async with preview_setup_lock:
            targets = dict(_resolve_light_targets(hass, store, call))
            zone = await dt_util.async_get_time_zone(str(hass.config.time_zone)) or UTC
            day: date = call.data.get("date") or dt_util.now(zone).date()
            if isinstance(day, datetime):
                day = day.date()
            start = _preview_datetime(day, start_time, zone)
            end = None
            if end_time is not None:
                end_day = day + timedelta(days=1) if end_time.replace(tzinfo=None) <= start.time() else day
                end = _preview_datetime(end_day, end_time, zone)
            # Start the countdown after every preview date is ready.
            geometries = await asyncio.gather(
                *(controller.async_prepare_preview_geometry(start, end) for controller in targets)
            )
            if preview_timer is not None:
                preview_timer.cancel()
            for controller in preview_controllers:
                previous = set(controller.clock_targets(active_clock))
                if not previous:
                    continue
                controller.clear_clock_override()
                dropped = previous.difference(targets.get(controller, ()))
                if dropped:
                    hass.async_create_task(controller.async_refresh(list(dropped), transition_override=0))
            active_clock = PlaybackClock(
                start,
                end,
                hass.loop.time,
                hass.loop.time(),
                duration,
                frequency=call.data.get("debug_playback_frequency", DEFAULT_PLAYBACK_FREQUENCY),
            )
            preview_controllers = tuple(targets)
            for (controller, entity_ids), geometry in zip(targets.items(), geometries, strict=True):
                controller.set_clock_override(active_clock, entity_ids, geometry)
            transition = call.data.get("debug_playback_transition", 1)
            update_preview(active_clock, transition, first=True)

    hass.services.async_register(DOMAIN, SERVICE_PREVIEW, async_handle_preview, schema=probatio.Schema(preview_fields))
    if preview_description is not None:
        async_set_service_schema(hass, DOMAIN, SERVICE_PREVIEW, preview_description)

    async def async_set_schedule(call: ServiceCall) -> None:
        raw_entity_ids: list[str] = list(call.data["entity_id"])
        wake_time: time | object | None = call.data.get("wake_time", _UNSET)
        sleep_time: time | object | None = call.data.get("sleep_time", _UNSET)
        auto_sleep_mode: bool | None = call.data.get("auto_sleep_mode")
        permanent: bool = bool(call.data.get("permanent", False))
        controllers = _get_controllers(store)
        owners = store.get("light_owners", {})
        owner_map = owners if isinstance(owners, dict) else {}

        seen_entry_ids: set[str] = set()
        switches = hass.data.get(SWITCH_COMPONENT)
        for entity_id in raw_entity_ids:
            entry_id = owner_map.get(entity_id)
            if entry_id is None and switches is not None:
                switch = switches.get_entity(entity_id)
                if isinstance(switch, ControllerSwitch):
                    entry_id = switch.entry_id
            if entry_id is None or entry_id in seen_entry_ids:
                continue
            controller = controllers.get(entry_id)
            if controller is None:
                continue
            seen_entry_ids.add(entry_id)
            try:
                await controller.async_set_schedule(
                    wake_time=wake_time,
                    sleep_time=sleep_time,
                    auto_sleep_mode=auto_sleep_mode,
                    permanent=permanent,
                )
            except OSError as err:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="schedule_save_failed") from err
        if not seen_entry_ids:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_managed_target")

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_SCHEDULE,
        async_set_schedule,
        schema=_SET_SCHEDULE_SCHEMA,
    )


def _async_remove_controller(hass: HomeAssistant, controller: Controller) -> bool:
    """Remove a controller and return True when no controllers remain."""
    store = hass.data.setdefault(DOMAIN, {})
    controllers: dict[str, Controller] = store.setdefault(_CONTROLLERS, {})
    controllers.pop(controller.entry_id, None)
    return not controllers


def _get_controllers(store: dict[str, object]) -> dict[str, Controller]:
    controllers = store.get(_CONTROLLERS, {})
    return controllers if isinstance(controllers, dict) else {}


def _preview_datetime(day: date, clock_time: time, zone: tzinfo) -> datetime:
    if day.year in (1, 9999):
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="preview_date_out_of_range")
    local = datetime.combine(day, clock_time, zone).replace(fold=0)
    if local.astimezone(UTC).astimezone(zone) != local:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="preview_time_nonexistent")
    return local


def _resolve_light_targets(
    hass: HomeAssistant, store: dict[str, object], call: ServiceCall
) -> list[tuple[Controller, list[str]]]:
    entity_ids: list[str] = call.data.get("entity_id", [])
    controller_ids: list[str] = call.data.get("controller_id", [])
    if not entity_ids and not controller_ids:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="manual_control_target_required")

    controllers = _get_controllers(store)
    grouped: dict[str, dict[str, None]] = {}
    owners = store.get("light_owners", {})
    owner_map = owners if isinstance(owners, dict) else {}
    for entity_id in expand_light_groups(hass, entity_ids):
        entry_id = owner_map.get(entity_id, "")
        if entry_id in controllers:
            grouped.setdefault(entry_id, {})[entity_id] = None

    for entry_id in controller_ids:
        if (controller := controllers.get(entry_id)) is not None and (attached := controller.managed_entity_ids):
            grouped.setdefault(entry_id, {}).update(dict.fromkeys(attached))

    if not grouped:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_managed_target")
    return [(controllers[entry_id], list(lights)) for entry_id, lights in grouped.items()]
