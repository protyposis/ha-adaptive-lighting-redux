"""Adaptive Lighting coordinator for one config entry."""

# pyright: reportMissingImports=false
from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from astral.sun import sun
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import (
    ATTR_DOMAIN,
    ATTR_ENTITY_ID,
    ATTR_SERVICE,
    ATTR_SERVICE_DATA,
    EVENT_CALL_SERVICE,
    SERVICE_TOGGLE,
    SERVICE_TURN_ON,
    STATE_ON,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, ServiceCall, State, callback
from homeassistant.helpers import sun as sun_helper
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .adaptation_engine import AdaptationDecision, AdaptationEngine
from .const import (
    AL_CONTEXT_ID_PREFIX,
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_OFFSET,
    CONF_SUNSET_OFFSET,
    CONF_TRANSITION,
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
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    BrightnessMode,
    WorkaroundType,
)
from .dispatcher import (
    ALDispatcher,
    ControllerTick,
    LightStateChanged,
    ManualServiceCall,
    SleepModeChanged,
)
from .hass_utils import setup_service_call_interceptor
from .horizon import (
    HorizonDataError,
    HorizonError,
    HorizonProfile,
    deserialize_horizon_profile,
    fetch_pvgis_horizon,
    serialize_horizon_profile,
    visible_sun_events_from_horizon,
)
from .light_controller import LightController
from .managed_light import ManagedLight, from_subentry
from .manual_control import ManualControlTracker, ServiceCallInfo
from .services import _async_remove_coordinator, async_setup_services, async_unload_services
from .sun_tracker import AdaptiveValues, SolarEvents, SunConfig, SunTracker
from .switch import is_adaptation_enabled
from .workarounds import resolve_workaround_type

_LOGGER = logging.getLogger(__name__)

type _EntityId = str
type _GroupEntityId = str
type _MemberEntityId = str
type _Unsub = Callable[[], None]

_COLOR_ATTRS = {
    "color_temp",
    "color_temp_kelvin",
    "hs_color",
    "rgb_color",
    "rgbw_color",
    "rgbww_color",
    "xy_color",
}


class AdaptiveLightingCoordinator:
    """Wire HA runtime to the pure-Python adaptive lighting modules."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry

        self.adaptation_engine = AdaptationEngine()
        self.light_controller = LightController(hass)
        self.dispatcher = ALDispatcher()

        self._lights: dict[_EntityId, ManagedLight] = {}
        self._active_lights: set[_EntityId] = set()
        self._subentry_ids: dict[_EntityId, str] = {}

        self._group_members: dict[_GroupEntityId, list[_MemberEntityId]] = {}
        self._member_to_groups: dict[_MemberEntityId, list[_GroupEntityId]] = {}
        self._member_unsubs: dict[_GroupEntityId, list[_Unsub]] = {}

        self._interval_unsubscriber: _Unsub | None = None
        self._service_call_unsubscriber: _Unsub | None = None
        self._intercept_unsubscribers: list[_Unsub] = []
        self._dispatcher_unsubs: list[_Unsub] = []
        self._manual_state_listeners: list[_Unsub] = []
        self._horizon_cache_key: tuple[float, float] | None = None
        self._horizon_cache: HorizonProfile | None = None

        # Registered by sensor.py / switch.py; called when new subentries arrive at runtime.
        self._new_subentry_handlers: list[Callable[[ConfigSubentry], None]] = []

    @property
    def entry_id(self) -> str:
        return self.entry.entry_id

    @property
    def managed_entity_ids(self) -> list[str]:
        return list(self._lights)

    def register_new_subentry_handler(self, handler: Callable[[ConfigSubentry], None]) -> None:
        self._new_subentry_handlers.append(handler)

    def notify_new_subentry(self, subentry: ConfigSubentry) -> None:
        for handler in self._new_subentry_handlers:
            handler(subentry)

    async def async_setup(self) -> None:
        """Initialize subentries, listeners, timer, and services."""
        for subentry in self.entry.subentries.values():
            if getattr(subentry, "subentry_type", None) != SUBENTRY_TYPE_LIGHT:
                continue
            await self.async_add_light(subentry, refresh=False)

        self._service_call_unsubscriber = self.hass.bus.async_listen(
            EVENT_CALL_SERVICE,
            self._async_handle_service_call,
        )

        for svc in (SERVICE_TURN_ON, SERVICE_TOGGLE):
            self._intercept_unsubscribers.append(
                setup_service_call_interceptor(
                    self.hass,
                    "light",
                    svc,
                    self._async_intercept_turn_on,
                )
            )

        self._dispatcher_unsubs.append(self.dispatcher.subscribe(ControllerTick, self._on_controller_tick))

        await async_setup_services(self.hass, self)

    async def async_unload(self) -> None:
        """Cancel timers, listeners, and services."""
        self._stop_timer()

        if self._service_call_unsubscriber is not None:
            self._service_call_unsubscriber()
            self._service_call_unsubscriber = None

        for unsub in self._intercept_unsubscribers:
            unsub()
        self._intercept_unsubscribers.clear()

        for light in self._lights.values():
            light.detach()
        self._lights.clear()
        self._active_lights.clear()

        for unsubs in self._member_unsubs.values():
            for unsub in unsubs:
                unsub()
        self._member_unsubs.clear()
        self._group_members.clear()
        self._member_to_groups.clear()

        for unsub in self._dispatcher_unsubs:
            unsub()
        self._dispatcher_unsubs.clear()
        self.dispatcher.clear()

        if _async_remove_coordinator(self.hass, self):
            await async_unload_services(self.hass)

    def async_add_manual_state_listener(self, listener: _Unsub) -> _Unsub:
        """Register a callback invoked whenever manual state changes."""
        self._manual_state_listeners.append(listener)

        def _remove() -> None:
            with contextlib.suppress(ValueError):
                self._manual_state_listeners.remove(listener)

        return _remove

    def _notify_manual_state_listeners(self) -> None:
        for listener in self._manual_state_listeners:
            listener()

    def notify_status_listeners(self) -> None:
        self._notify_manual_state_listeners()

    async def async_refresh(
        self, entity_ids: list[str] | None = None, *, transition_override: int | None = None
    ) -> None:
        """Compute and apply current adaptive values to managed lights."""
        today_events = await self.hass.async_add_executor_job(self._get_solar_events)
        if today_events is None:
            return

        now = dt_util.utcnow()
        configured_transition = int(self.entry.options.get(CONF_TRANSITION, DEFAULT_TRANSITION))
        transition = transition_override if transition_override is not None else configured_transition
        sun_pos = SunTracker.sun_position(now, today_events)

        targets = entity_ids or self.managed_entity_ids
        for entity_id in targets:
            light = self._lights.get(entity_id)
            if light is None or not light.is_on:
                continue

            if not self._is_enabled(entity_id):
                continue

            state = self.hass.states.get(entity_id)
            if state is None:
                continue

            caps = light.capabilities
            if caps is None:
                caps = await light.async_fetch_capabilities(self.hass)
            if caps is None:
                continue

            adaptive_values = SunTracker(self._get_sun_config(entity_id)).compute_from_position(sun_pos)
            decision = self._build_decision(
                entity_id=entity_id,
                light=light,
                adaptive_values=adaptive_values,
                transition=transition,
            )
            if decision.has_changes:
                await self.light_controller.async_apply(decision)

    async def async_add_light(self, subentry: ConfigSubentry, refresh: bool = True) -> None:
        """Add a new light subentry at runtime."""
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
        if not entity_id:
            return

        light = from_subentry(subentry.data, entity_id)
        self._lights[entity_id] = light
        self._subentry_ids[entity_id] = subentry.subentry_id

        workaround = (
            resolve_workaround_type(self.hass, entity_id)
            if light.workaround == WorkaroundType.AUTO
            else light.workaround
        )
        self.light_controller.set_workaround(entity_id, workaround)

        state = self.hass.states.get(entity_id)
        if state is not None:
            light.seed_from_ha_state(state.state, state.attributes)
            if light.is_on:
                self._active_lights.add(entity_id)

        light.state_unsub = async_track_state_change_event(
            self.hass,
            [entity_id],
            self._async_handle_state_change,
        )

        self._register_group_members(entity_id)

        if refresh:
            await self.async_refresh([entity_id], transition_override=0)

        self._update_timer()

    async def async_remove_light(self, entity_id: str) -> None:
        """Remove a managed light at runtime."""
        light = self._lights.pop(entity_id, None)
        if light is not None:
            light.detach()

        self._active_lights.discard(entity_id)
        self._subentry_ids.pop(entity_id, None)
        self.light_controller.remove_workaround(entity_id)
        self._unregister_group_members(entity_id)
        self._update_timer()

    async def async_set_manual_control(self, entity_ids: list[str], manual_control: bool) -> None:
        """Set or clear manual control flags for target lights."""
        for entity_id in self._expand_groups(entity_ids):
            light = self._lights.get(entity_id)
            if light is None:
                continue
            if manual_control:
                light.mark_manual(brightness=True, color=True)
            else:
                light.reset_manual()
        self._notify_manual_state_listeners()

    async def set_sleep_mode(self, entity_id: str, enabled: bool) -> None:
        """Set sleep mode for a specific light and apply immediately."""
        light = self._lights.get(entity_id)
        if light is None:
            return
        light.handle_sleep_mode_changed(enabled)
        self.dispatcher.dispatch(SleepModeChanged(entity_id=entity_id, enabled=enabled))
        await self.async_refresh([entity_id])

    def get_light(self, entity_id: str) -> ManagedLight | None:
        return self._lights.get(entity_id)

    def _register_group_members(self, group_entity_id: _GroupEntityId) -> None:
        state = self.hass.states.get(group_entity_id)
        if state is None:
            return
        raw = state.attributes.get(ATTR_ENTITY_ID)
        members: list[_MemberEntityId] = list(raw) if isinstance(raw, (list, tuple)) else []
        if not members:
            return

        self._group_members[group_entity_id] = members
        for member in members:
            self._member_to_groups.setdefault(member, [])
            if group_entity_id not in self._member_to_groups[member]:
                self._member_to_groups[member].append(group_entity_id)

        self._member_unsubs[group_entity_id] = [
            async_track_state_change_event(
                self.hass,
                [member],
                self._async_handle_member_state_change,
            )
            for member in members
        ]

    def _unregister_group_members(self, group_entity_id: _GroupEntityId) -> None:
        for unsub in self._member_unsubs.pop(group_entity_id, []):
            unsub()
        for member in self._group_members.pop(group_entity_id, []):
            groups = self._member_to_groups.get(member, [])
            with contextlib.suppress(ValueError):
                groups.remove(group_entity_id)
            if not groups:
                self._member_to_groups.pop(member, None)

    @callback
    def _async_handle_member_state_change(self, event: Event[EventStateChangedData]) -> None:
        member_id: _MemberEntityId = event.data["entity_id"]
        old_state: State | None = event.data.get("old_state")
        new_state: State | None = event.data.get("new_state")
        old_str = old_state.state if old_state is not None else None
        new_str = new_state.state if new_state is not None else None

        if new_str != STATE_ON or old_str == STATE_ON:
            return

        for group_entity_id in self._member_to_groups.get(member_id, []):
            if self._lights.get(group_entity_id) is not None:
                self.hass.async_create_task(self.async_refresh([group_entity_id], transition_override=0))

    def _expand_groups(self, entity_ids: list[_EntityId]) -> list[_EntityId]:
        expanded: list[_EntityId] = []
        for entity_id in entity_ids:
            members = self._group_members.get(entity_id)
            if members:
                expanded.extend(members)
            else:
                expanded.append(entity_id)
        return expanded

    def _is_enabled(self, entity_id: str) -> bool:
        subentry_id = self._subentry_ids.get(entity_id, "")
        return is_adaptation_enabled(self.hass, self.entry_id, subentry_id)

    def _get_solar_events(self) -> SolarEvents | None:
        """Build today's solar events from Home Assistant's astral location."""
        try:
            location, _elevation = sun_helper.get_astral_location(self.hass)
            today = date.today()
            solar = sun(location.observer, date=today, tzinfo=location.timezone)
            visible_sunrise, visible_sunset = self._get_visible_sun_events(today)
            return SolarEvents(
                dawn=dt_util.as_utc(solar["dawn"]),
                sunrise=dt_util.as_utc(solar["sunrise"])
                + timedelta(
                    minutes=int(
                        self.entry.options.get(
                            CONF_SUNRISE_OFFSET,
                            DEFAULT_SUNRISE_OFFSET,
                        )
                    )
                ),
                noon=dt_util.as_utc(solar["noon"]),
                sunset=dt_util.as_utc(solar["sunset"])
                + timedelta(
                    minutes=int(
                        self.entry.options.get(
                            CONF_SUNSET_OFFSET,
                            DEFAULT_SUNSET_OFFSET,
                        )
                    )
                ),
                dusk=dt_util.as_utc(solar["dusk"]),
                visible_sunrise=visible_sunrise,
                visible_sunset=visible_sunset,
            )
        except Exception:
            _LOGGER.exception("Failed to compute solar events for %s", self.entry_id)
            return None

    def _get_visible_sun_events(self, day: date) -> tuple[datetime | None, datetime | None]:
        """Build terrain-aware visible sun events from Home Assistant location."""
        try:
            location, _elevation = sun_helper.get_astral_location(self.hass)
            latitude = float(location.observer.latitude)
            longitude = float(location.observer.longitude)
            horizon = self._get_horizon(latitude, longitude)
            visible = visible_sun_events_from_horizon(
                latitude=latitude,
                longitude=longitude,
                day=day,
                timezone_name=str(location.timezone),
                horizon=horizon,
                step_seconds=60,
            )
            return (
                dt_util.as_utc(visible.sunrise.visible_time) if visible.sunrise.visible_time is not None else None,
                dt_util.as_utc(visible.sunset.visible_time) if visible.sunset.visible_time is not None else None,
            )
        except HorizonError as exc:
            _LOGGER.debug("Visible sunrise/sunset unavailable for %s: %s", self.entry_id, exc)
            return None, None

    def _get_horizon(self, latitude: float, longitude: float) -> HorizonProfile:
        cache_key = (round(latitude, 6), round(longitude, 6))
        if self._horizon_cache_key == cache_key and self._horizon_cache is not None:
            return self._horizon_cache

        cache_file = (
            Path(self.hass.config.path(".storage", "adaptive_lighting_redux"))
            / f"pvgis_{cache_key[0]}_{cache_key[1]}.csv"
        )

        if cache_file.exists():
            try:
                profile = deserialize_horizon_profile(cache_file.read_text(encoding="utf-8"))
                self._horizon_cache_key = cache_key
                self._horizon_cache = profile
                return profile
            except HorizonDataError, OSError:
                _LOGGER.debug("Horizon disk cache unreadable, re-fetching from PVGIS: %s", cache_file)

        horizon = fetch_pvgis_horizon(latitude=latitude, longitude=longitude, timeout_seconds=20)

        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(serialize_horizon_profile(horizon), encoding="utf-8")
        except OSError:
            _LOGGER.debug("Could not write horizon disk cache: %s", cache_file)

        self._horizon_cache_key = cache_key
        self._horizon_cache = horizon
        return horizon

    def _get_sun_config(self, entity_id: str) -> SunConfig:
        """Return effective sun config for a light."""
        options = self.entry.options
        light = self._lights.get(entity_id)
        overrides = light.overrides if light is not None else None
        return SunConfig(
            min_color_temp=overrides.min_color_temp
            if overrides and overrides.min_color_temp is not None
            else int(options.get(CONF_MIN_COLOR_TEMP, DEFAULT_MIN_COLOR_TEMP)),
            max_color_temp=overrides.max_color_temp
            if overrides and overrides.max_color_temp is not None
            else int(options.get(CONF_MAX_COLOR_TEMP, DEFAULT_MAX_COLOR_TEMP)),
            min_brightness=overrides.min_brightness
            if overrides and overrides.min_brightness is not None
            else int(options.get(CONF_MIN_BRIGHTNESS, DEFAULT_MIN_BRIGHTNESS)),
            max_brightness=overrides.max_brightness
            if overrides and overrides.max_brightness is not None
            else int(options.get(CONF_MAX_BRIGHTNESS, DEFAULT_MAX_BRIGHTNESS)),
            sleep_color_temp=int(options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
            sleep_brightness=int(options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            brightness_mode=_coerce_brightness_mode(options.get(CONF_BRIGHTNESS_MODE, BrightnessMode.DEFAULT)),
        )

    def _get_adapt_mode(self, entity_id: str) -> AdaptMode:
        """Return effective adapt mode for a light."""
        light = self._lights.get(entity_id)
        if light is not None and light.overrides.adapt_mode is not None:
            return light.overrides.adapt_mode
        return AdaptMode(self.entry.options.get(CONF_ADAPT_MODE, DEFAULT_ADAPT_MODE))

    def _build_decision(
        self,
        *,
        entity_id: str,
        light: ManagedLight,
        adaptive_values: AdaptiveValues,
        transition: int,
    ) -> AdaptationDecision:
        """Create an adaptation decision for one light."""
        caps = light.capabilities
        if caps is None:
            return AdaptationDecision(entity_id=entity_id, service_data={})

        tracker = ManualControlTracker()
        tracker._states[entity_id] = light.manual

        return self.adaptation_engine.compute(
            entity_id=entity_id,
            adaptive_values=adaptive_values,
            capabilities=caps,
            manual_tracker=tracker,
            adapt_mode=self._get_adapt_mode(entity_id),
            sleep_mode=light.sleep_mode,
            sleep_brightness_pct=int(self.entry.options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            sleep_color_temp=int(self.entry.options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
        ).with_transition(transition)

    def _start_timer(self) -> None:
        if self._interval_unsubscriber is not None:
            return
        interval_seconds = int(self.entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL))
        self._interval_unsubscriber = async_track_time_interval(
            self.hass,
            self._async_handle_interval,
            timedelta(seconds=interval_seconds),
        )

    def _stop_timer(self) -> None:
        if self._interval_unsubscriber is not None:
            self._interval_unsubscriber()
            self._interval_unsubscriber = None

    def _update_timer(self) -> None:
        if self._active_lights:
            self._start_timer()
        else:
            self._stop_timer()

    def _on_controller_tick(self, event: ControllerTick) -> None:
        for entity_id, light in self._lights.items():
            if not light.is_on:
                continue
            self.hass.async_create_task(self._async_apply_tick(entity_id, light, event))

    async def _async_apply_tick(self, entity_id: str, light: ManagedLight, tick: ControllerTick) -> None:
        if not self._is_enabled(entity_id):
            return
        caps = light.capabilities
        if caps is None:
            caps = await light.async_fetch_capabilities(self.hass)
        if caps is None:
            return
        adaptive_values = SunTracker(self._get_sun_config(entity_id)).compute_from_position(tick.sun_position)
        decision = self._build_decision(
            entity_id=entity_id,
            light=light,
            adaptive_values=adaptive_values,
            transition=tick.transition,
        )
        if decision.has_changes:
            await self.light_controller.async_apply(decision)

    @callback
    def _async_handle_interval(self, now: datetime) -> None:
        """Compute solar events and fire a ControllerTick."""

        async def _fire() -> None:
            solar_events = await self.hass.async_add_executor_job(self._get_solar_events)
            if solar_events is None:
                return
            transition = int(self.entry.options.get(CONF_TRANSITION, DEFAULT_TRANSITION))
            sun_pos = SunTracker.sun_position(now, solar_events)
            self.dispatcher.dispatch(
                ControllerTick(now=now, solar_events=solar_events, transition=transition, sun_position=sun_pos)
            )

        self.hass.async_create_task(_fire())

    async def _async_intercept_turn_on(self, call: ServiceCall, data: dict[str, object]) -> None:
        context_id: str = call.context.id if call.context else ""
        if context_id.startswith(AL_CONTEXT_ID_PREFIX):
            return

        raw_entity_id = data.get(ATTR_ENTITY_ID)
        if raw_entity_id is None:
            return
        entity_ids: list[str] = (
            [raw_entity_id]
            if isinstance(raw_entity_id, str)
            else [str(e) for e in raw_entity_id]
            if isinstance(raw_entity_id, (list, tuple))
            else []
        )

        # Detect explicit brightness/color in the incoming call *before* any mutations.
        # We check both top-level data and the preprocessed "params" sub-key.
        params_snapshot = _params_dict(data)
        call_has_brightness = "brightness" in params_snapshot or "brightness_pct" in params_snapshot
        call_has_color = any(attr in params_snapshot for attr in _COLOR_ATTRS)

        today_events = await self.hass.async_add_executor_job(self._get_solar_events)
        if today_events is None:
            return

        now = dt_util.utcnow()
        sun_pos = SunTracker.sun_position(now, today_events)

        for entity_id in entity_ids:
            light = self._lights.get(entity_id)
            if light is None:
                continue

            if not self._is_enabled(entity_id):
                continue

            state = self.hass.states.get(entity_id)
            if state is not None and state.state == STATE_ON:
                continue

            # Reset manual state for a fresh turn-on, then immediately re-mark
            # any attributes the caller explicitly provided — those are manual.
            light.reset_manual()
            if call_has_brightness or call_has_color:
                light.mark_manual(brightness=call_has_brightness, color=call_has_color)
                _LOGGER.debug(
                    "Intercepted turn-on for %s: caller specified brightness=%s color=%s, marking manual",
                    entity_id,
                    call_has_brightness,
                    call_has_color,
                )

            if light.capabilities is None:
                await light.async_fetch_capabilities(self.hass)

            adaptive_values = SunTracker(self._get_sun_config(entity_id)).compute_from_position(sun_pos)

            patch = light.build_turn_on_patch(
                adapt_mode=self._get_adapt_mode(entity_id),
                adaptive_values=adaptive_values,
                sleep_brightness_pct=int(self.entry.options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
                sleep_color_temp=int(self.entry.options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
            )
            if patch is None:
                continue

            params = _params_dict(data)
            if "brightness" in patch:
                params["brightness"] = patch["brightness"]
            if "color_temp_kelvin" in patch:
                params["color_temp_kelvin"] = patch["color_temp_kelvin"]
            params["transition"] = 0

            _LOGGER.debug(
                "Intercepted turn-on for %s, injecting adaptive values: brightness=%s color_temp_kelvin=%s",
                entity_id,
                patch.get("brightness"),
                patch.get("color_temp_kelvin"),
            )

    @callback
    def _async_handle_state_change(self, event: Event[EventStateChangedData]) -> None:
        """Translate HA state-change events into internal LightStateChanged events."""
        entity_id: str = event.data["entity_id"]
        light = self._lights.get(entity_id)
        if light is None:
            return

        old_state: State | None = event.data.get("old_state")
        new_state: State | None = event.data.get("new_state")

        new_state_str = new_state.state if new_state is not None else None
        old_state_str = old_state.state if old_state is not None else None
        attributes = new_state.attributes if new_state is not None else {}

        light.handle_state_changed(new_state_str, old_state_str, attributes)

        if entity_id in self._group_members:
            new_members_raw = attributes.get(ATTR_ENTITY_ID)
            new_members: list[_MemberEntityId] = (
                list(new_members_raw) if isinstance(new_members_raw, (list, tuple)) else []
            )
            if new_members != self._group_members.get(entity_id):
                self._unregister_group_members(entity_id)
                self._register_group_members(entity_id)

        if light.is_on:
            self._active_lights.add(entity_id)
        else:
            self._active_lights.discard(entity_id)

        self._update_timer()

        if new_state_str != old_state_str:
            self._notify_manual_state_listeners()

        self.dispatcher.dispatch(
            LightStateChanged(
                entity_id=entity_id,
                new_state=new_state_str,
                old_state=old_state_str,
                attributes=dict(attributes),
            )
        )

    @callback
    def _async_handle_service_call(self, event: Event[Mapping[str, object]]) -> None:
        """Detect manual light.turn_on calls and dispatch ManualServiceCall."""
        if event.data.get(ATTR_DOMAIN) != "light":
            return
        if event.data.get(ATTR_SERVICE) != SERVICE_TURN_ON:
            return

        context_id: str = event.context.id if event.context else ""
        if context_id.startswith(AL_CONTEXT_ID_PREFIX):
            return

        raw_service_data = event.data.get(ATTR_SERVICE_DATA) or {}
        service_data: Mapping[str, object] = raw_service_data if isinstance(raw_service_data, Mapping) else {}
        has_brightness = "brightness" in service_data or "brightness_pct" in service_data
        has_color = any(attr in service_data for attr in _COLOR_ATTRS)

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

        changed = False
        for entity_id in self._expand_groups(entity_ids):
            light = self._lights.get(entity_id)
            if light is None:
                continue
            light_was_on = light.is_on
            info = ServiceCallInfo(
                context_id=context_id,
                entity_id=entity_id,
                has_brightness=has_brightness,
                has_color=has_color,
                light_was_on=light_was_on,
            )
            light.handle_manual_service_call(info, self._get_adapt_mode(entity_id))
            self.dispatcher.dispatch(
                ManualServiceCall(
                    entity_id=entity_id,
                    context_id=context_id,
                    has_brightness=has_brightness,
                    has_color=has_color,
                    light_was_on=light_was_on,
                )
            )
            changed = True

        if changed:
            self._notify_manual_state_listeners()

    @property
    def controller_name(self) -> str:
        return self.entry.title or self.entry_id


def _coerce_brightness_mode(value: object) -> Literal["default", "linear", "tanh"]:
    """Normalize the configured brightness mode to the SunConfig literal type."""
    raw = value.value if isinstance(value, BrightnessMode) else str(value)
    if raw == BrightnessMode.LINEAR:
        return "linear"
    if raw == BrightnessMode.TANH:
        return "tanh"
    return "default"


def _params_dict(data: dict[str, object]) -> dict[str, object]:
    """Return the mutable params sub-dict if present, otherwise the data dict itself.

    HA's light domain moves non-entity kwargs under data["params"] before dispatching
    to entity handlers. The interceptor must inject adaptive values into that sub-dict.
    """
    params = data.get("params")
    if isinstance(params, dict):
        return params
    return data
