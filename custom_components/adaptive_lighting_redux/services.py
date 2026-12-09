"""Service handlers for Adaptive Lighting."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import TYPE_CHECKING

import probatio
from homeassistant.components.switch.const import DATA_COMPONENT as SWITCH_COMPONENT
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import _UNSET, DOMAIN, SERVICE_PREVIEW, SERVICE_SET_MANUAL_CONTROL, SERVICE_SET_SCHEDULE
from .group_expansion import expand_light_groups
from .preview import Preview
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

_PREVIEW_SCHEMA = probatio.Schema(
    {
        **_LIGHT_TARGET_FIELDS,
        probatio.Optional("start_time", default=time.min): cv.time,
        probatio.Optional("end_time"): cv.time,
        probatio.Optional("date"): cv.date,
        probatio.Optional("duration"): probatio.Coerce(float),
    }
)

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


async def async_register_services(hass: HomeAssistant) -> None:
    """Register domain services. Safe to call multiple times."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL):
        return

    store = hass.data.setdefault(DOMAIN, {})
    preview_setup_lock = asyncio.Lock()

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
        start_time: time = call.data["start_time"]
        end_time: time | None = call.data.get("end_time")
        duration: float = call.data.get("duration", 30 if end_time is None else 120)
        if not 1 <= duration <= _MAX_PREVIEW_DURATION:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="preview_duration_invalid")
        # A light cannot follow two preview clocks. Allow one preview across all
        # controllers rather than track concurrent sessions and detect overlapping targets.
        if preview_setup_lock.locked() or any(
            controller.has_preview for controller in _get_controllers(store).values()
        ):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="preview_already_running")
        targets = _resolve_light_targets(hass, store, call)
        async with preview_setup_lock:
            zone = await dt_util.async_get_time_zone(str(hass.config.time_zone)) or UTC
            day: date = call.data.get("date") or dt_util.now(zone).date()
            if isinstance(day, datetime):
                day = day.date()
            start = _preview_datetime(day, start_time, zone)
            end = None
            if end_time is not None:
                end_day = day + timedelta(days=1) if end_time.replace(tzinfo=None) <= start.time() else day
                end = _preview_datetime(end_day, end_time, zone)
            days = (day, end.date()) if end is not None and end.date() != day else (day,)
            geometry = await asyncio.gather(
                *(controller.async_prepare_preview(days, zone) for controller, _ in targets)
            )
            preview = Preview(start, end, hass.loop.time(), duration)
            for (controller, entity_ids), solar_by_day in zip(targets, geometry, strict=True):
                controller.start_preview(entity_ids, preview, solar_by_day)

    hass.services.async_register(DOMAIN, SERVICE_PREVIEW, async_handle_preview, schema=_PREVIEW_SCHEMA)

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
