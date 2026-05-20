"""Adaptive Lighting controller for one config entry."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from astral.sun import dawn as astral_dawn
from astral.sun import dusk as astral_dusk
from astral.sun import elevation as astral_elevation
from astral.sun import noon as astral_noon
from astral.sun import sunrise as astral_sunrise
from astral.sun import sunset as astral_sunset
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import sun as sun_helper
from homeassistant.helpers.area_registry import EVENT_AREA_REGISTRY_UPDATED
from homeassistant.helpers.device_registry import EVENT_DEVICE_REGISTRY_UPDATED
from homeassistant.helpers.entity_registry import EVENT_ENTITY_REGISTRY_UPDATED
from homeassistant.helpers.event import (
    async_track_point_in_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.color import color_temperature_to_rgb as _ha_kelvin_to_rgb

from .adaptation_engine import AdaptationDecision, AdaptationEngine
from .al_context import is_al_context
from .area_resolver import RoomClampCalculator
from .capability_checker import LightCapabilities
from .const import (
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_COLOR_MODE,
    CONF_DAYLIGHT_MAX,
    CONF_DAYLIGHT_MIN,
    CONF_EARLIEST_SUNRISE,
    CONF_EARLIEST_SUNSET,
    CONF_EVENING_RAMP_MAX,
    CONF_EVENING_RAMP_MIN,
    CONF_INTERVAL,
    CONF_LATEST_SUNRISE,
    CONF_LATEST_SUNSET,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_MORNING_RAMP_MAX,
    CONF_MORNING_RAMP_MIN,
    CONF_ROOM_COLOR_NORMALIZATION,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SLEEP_TRANSITION,
    CONF_SUNRISE_EVENT,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_EVENT,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    DEFAULT_ADAPT_MODE,
    DEFAULT_COLOR_MODE,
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
    SUBENTRY_TYPE_LIGHT,
    TRANSITION_SAFETY_MARGIN_S,
    AdaptMode,
    BrightnessMode,
    ColorTemperatureMode,
    WorkaroundType,
    coerce_adapt_mode,
)
from .daylight_control import DaylightLimitsConfig, DaylightWindow, synthesize_daylight_window
from .device_helpers import attach_subentry_to_light_device
from .dispatcher import (
    ALDispatcher,
    ConfigUpdated,
    ControllerConfigUpdated,
    ControllerTick,
    ExternalTurnOnDetected,
    LightStateChanged,
    ManualServiceCall,
    SleepModeChanged,
    SolarEventsRefreshed,
)
from .event_resolver import resolve_anchor
from .external_turn_on import classify_external_turn_on
from .group_expansion import expand_light_groups
from .horizon import (
    HorizonError,
    visible_sun_events_from_horizon,
)
from .horizon_cache import get_horizon_cache, teardown_horizon_cache
from .light_adapter import LightAdapter
from .managed_light import ManagedLight, from_subentry
from .manual_control import ManualControlTracker, ServiceCallInfo
from .services import _async_remove_controller, async_add_controller, async_unload_services
from .sun_events import SunEventId
from .sun_tracker import AdaptiveValues, CurveConfig, LightClamp, SolarEvents, SunTracker, clamp_adaptive_values
from .switch import is_adaptation_enabled
from .workarounds import resolve_workaround_type

_LOGGER = logging.getLogger(__name__)


type _EntityId = str
type _Unsub = Callable[[], None]


def _kelvin_to_rgb(kelvin: int) -> tuple[int, int, int]:
    r, g, b = _ha_kelvin_to_rgb(kelvin)
    return (round(r), round(g), round(b))


class Controller:
    """Wire HA runtime to the pure-Python adaptive lighting modules."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry

        self.adaptation_engine = AdaptationEngine()
        self.light_controller = LightAdapter(hass)
        self.dispatcher = ALDispatcher()
        self._room_clamp = RoomClampCalculator()

        self._lights: dict[_EntityId, ManagedLight] = {}
        self._active_lights: set[_EntityId] = set()
        self._subentry_ids: dict[_EntityId, str] = {}

        self._interval_unsubscriber: _Unsub | None = None
        self._current_interval_seconds: int | None = None
        self._last_options_snapshot: dict[str, object] = {}
        self._solar_events: SolarEvents | None = None
        self._daylight_window_real: DaylightWindow | None = None
        self._daylight_window_user: DaylightWindow | None = None
        self._midnight_unsub: _Unsub | None = None
        self._sun_elevation_cache: tuple[float, float] | None = None
        self._dispatcher_unsubs: list[_Unsub] = []
        self._manual_state_listeners: list[_Unsub] = []

        self._capability_lookup: dict[str, LightCapabilities] | None = None
        self._entity_ids_list: list[str] | None = None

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

        self._dispatcher_unsubs.append(self.dispatcher.subscribe(ControllerTick, self._on_controller_tick))
        self._dispatcher_unsubs.append(
            self.dispatcher.subscribe(ControllerConfigUpdated, self._on_controller_config_updated)
        )
        self._dispatcher_unsubs.append(self.dispatcher.subscribe(ConfigUpdated, self._on_config_updated))
        self._dispatcher_unsubs.append(
            self.dispatcher.subscribe(ExternalTurnOnDetected, self._on_external_turn_on_detected)
        )

        # Invalidate the per-room CT clamp cache only when an HA registry actually
        # changes - never per tick. This keeps the per-tick cost at O(dict-lookup).
        # Cast each EventType (a str subclass) to str because EventType is invariant
        # in its data param and pyright won't unify across the three registry types.
        self._dispatcher_unsubs.append(
            self.hass.bus.async_listen(str(EVENT_ENTITY_REGISTRY_UPDATED), self._on_registry_updated)
        )
        self._dispatcher_unsubs.append(
            self.hass.bus.async_listen(str(EVENT_DEVICE_REGISTRY_UPDATED), self._on_registry_updated)
        )
        self._dispatcher_unsubs.append(
            self.hass.bus.async_listen(str(EVENT_AREA_REGISTRY_UPDATED), self._on_registry_updated)
        )

        async_add_controller(self.hass, self)

        await self._async_refresh_solar_events()

        self._last_options_snapshot = dict(self.entry.options)

    async def async_unload(self) -> None:
        """Cancel timers, listeners, and services."""
        self._stop_timer()

        if self._midnight_unsub is not None:
            self._midnight_unsub()
            self._midnight_unsub = None

        self._clear_owned_light_owners(list(self._lights))

        for light in self._lights.values():
            light.detach()
        self._lights.clear()
        self._active_lights.clear()

        for unsub in self._dispatcher_unsubs:
            unsub()
        self._dispatcher_unsubs.clear()
        self.dispatcher.clear()

        if _async_remove_controller(self.hass, self):
            await async_unload_services(self.hass)
            teardown_horizon_cache(self.hass)

    def async_add_manual_state_listener(self, listener: _Unsub) -> _Unsub:
        """Register a callback invoked whenever manual state changes."""
        self._manual_state_listeners.append(listener)

        def _remove() -> None:
            with contextlib.suppress(ValueError):
                self._manual_state_listeners.remove(listener)

        return _remove

    def _notify_manual_state_listeners(self) -> None:
        for listener in list(self._manual_state_listeners):
            self.hass.loop.call_soon_threadsafe(listener)

    def notify_status_listeners(self) -> None:
        self._notify_manual_state_listeners()

    async def async_refresh(
        self, entity_ids: list[str] | None = None, *, transition_override: int | None = None
    ) -> None:
        """Compute and apply current adaptive values to managed lights."""
        now = dt_util.utcnow()
        configured_transition = int(self.entry.options.get(CONF_TRANSITION, DEFAULT_TRANSITION))
        transition = transition_override if transition_override is not None else configured_transition
        sun_pos = self._safe_sun_position(now, self._solar_events, self._daylight_window_user)
        sun_elevation_deg = await self._async_get_sun_elevation_deg(now)
        shared_values = SunTracker(self._get_curve_config()).compute_from_position(
            sun_pos, sun_elevation_deg, now=now, events=self._solar_events, daylight_window=self._daylight_window_user
        )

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

            adaptive_values = clamp_adaptive_values(
                shared_values,
                LightClamp(
                    min_brightness=light.overrides.min_brightness,
                    max_brightness=light.overrides.max_brightness,
                    min_color_temp=light.overrides.min_color_temp,
                    max_color_temp=light.overrides.max_color_temp,
                ),
            )
            light.record_compute_inputs(adaptive_values, self._kelvin_clamp_for(entity_id))
            decision = self._build_decision(
                entity_id=entity_id,
                light=light,
                adaptive_values=adaptive_values,
                transition=transition,
            )
            if decision.has_changes and not light.matches_last_applied(decision.service_data):
                await self.light_controller.async_apply(decision)
                light.record_applied(decision.service_data)
                light.mark_transition(now, transition, TRANSITION_SAFETY_MARGIN_S)

    async def async_add_light(self, subentry: ConfigSubentry, refresh: bool = True) -> None:
        """Add a new light subentry at runtime."""
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
        if not entity_id:
            return

        light = from_subentry(subentry.data, entity_id)
        self._lights[entity_id] = light
        self._subentry_ids[entity_id] = subentry.subentry_id
        self._register_light_owner(entity_id)
        attach_subentry_to_light_device(self.hass, self.entry_id, subentry.subentry_id, entity_id)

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

        if refresh:
            await self.async_refresh([entity_id], transition_override=0)

        self._invalidate_room_clamp_cache()
        self._update_timer()

    async def async_remove_light(self, entity_id: str) -> None:
        """Remove a managed light at runtime."""
        light = self._lights.pop(entity_id, None)
        if light is not None:
            light.detach()

        self._active_lights.discard(entity_id)
        self._subentry_ids.pop(entity_id, None)
        self._get_light_owners().pop(entity_id, None)
        self.light_controller.remove_workaround(entity_id)
        self._invalidate_room_clamp_cache()
        self._update_timer()

    async def async_update_light(self, subentry: ConfigSubentry) -> None:
        """Re-apply subentry data to an existing managed light."""
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
        if not entity_id:
            return
        existing = self._lights.get(entity_id)
        if existing is None:
            return

        rebuilt = from_subentry(subentry.data, entity_id)
        if rebuilt.overrides == existing.overrides and rebuilt.workaround == existing.workaround:
            return

        existing.overrides = rebuilt.overrides
        existing.workaround = rebuilt.workaround

        workaround = (
            resolve_workaround_type(self.hass, entity_id)
            if rebuilt.workaround == WorkaroundType.AUTO
            else rebuilt.workaround
        )
        self.light_controller.set_workaround(entity_id, workaround)

        self.dispatcher.dispatch(ConfigUpdated(entity_id=entity_id))

    async def async_set_manual_control(self, entity_ids: list[str], manual_control: bool) -> None:
        """Set or clear manual control flags for target lights."""
        for entity_id in expand_light_groups(self.hass, entity_ids):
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
        sleep_transition = int(self.entry.options.get(CONF_SLEEP_TRANSITION, DEFAULT_SLEEP_TRANSITION))
        await self.async_refresh([entity_id], transition_override=sleep_transition)

    def get_light(self, entity_id: str) -> ManagedLight | None:
        return self._lights.get(entity_id)

    def _safe_sun_position(
        self, now: datetime, events: SolarEvents | None, daylight_window: DaylightWindow | None = None
    ) -> float | None:
        return SunTracker.sun_position(now, events, daylight_window)

    def _is_enabled(self, entity_id: str) -> bool:
        subentry_id = self._subentry_ids.get(entity_id, "")
        return is_adaptation_enabled(self.hass, self.entry_id, subentry_id)

    async def _async_refresh_solar_events(self) -> None:
        """Recompute solar events and daylight windows for today, then schedule next midnight refresh."""
        try:
            location, _elevation = sun_helper.get_astral_location(self.hass)
        except ValueError:
            _LOGGER.debug("No location configured, solar events unavailable for %s", self.entry_id)
            self._solar_events = None
            self._daylight_window_real = None
            self._daylight_window_user = None
            self.dispatcher.dispatch(
                SolarEventsRefreshed(
                    solar_events=None,
                    daylight_window_real=None,
                    daylight_window_user=None,
                )
            )
            self._schedule_next_midnight_refresh()
            return
        tz = location.timezone
        tzinfo = ZoneInfo(tz) if isinstance(tz, str) else tz
        today = dt_util.now(tzinfo).date()
        observer = location.observer
        options = self.entry.options

        sunrise_event = _coerce_sun_event(options.get(CONF_SUNRISE_EVENT), DEFAULT_SUNRISE_EVENT)
        sunset_event = _coerce_sun_event(options.get(CONF_SUNSET_EVENT), DEFAULT_SUNSET_EVENT)
        sunrise_offset = int(options.get(CONF_SUNRISE_OFFSET_MINUTES, DEFAULT_OFFSET_MINUTES))
        sunset_offset = int(options.get(CONF_SUNSET_OFFSET_MINUTES, DEFAULT_OFFSET_MINUTES))
        earliest_sunrise = _coerce_optional_time(options.get(CONF_EARLIEST_SUNRISE))
        latest_sunrise = _coerce_optional_time(options.get(CONF_LATEST_SUNRISE))
        earliest_sunset = _coerce_optional_time(options.get(CONF_EARLIEST_SUNSET))
        latest_sunset = _coerce_optional_time(options.get(CONF_LATEST_SUNSET))

        try:
            raw_dawn = dt_util.as_utc(
                await self.hass.async_add_executor_job(
                    lambda: astral_dawn(observer, today, depression=6, tzinfo=tzinfo)
                )
            )
        except ValueError, AttributeError:
            raw_dawn = None

        try:
            raw_sunrise = dt_util.as_utc(
                await self.hass.async_add_executor_job(lambda: astral_sunrise(observer, today, tzinfo=tzinfo))
            )
        except ValueError, AttributeError:
            raw_sunrise = None

        raw_solar_noon = dt_util.as_utc(
            await self.hass.async_add_executor_job(lambda: astral_noon(observer, today, tzinfo=tzinfo))
        )
        noon_elevation_deg = float(
            await self.hass.async_add_executor_job(lambda: astral_elevation(observer, raw_solar_noon))
        )

        try:
            raw_sunset = dt_util.as_utc(
                await self.hass.async_add_executor_job(lambda: astral_sunset(observer, today, tzinfo=tzinfo))
            )
        except ValueError, AttributeError:
            raw_sunset = None

        try:
            raw_dusk = dt_util.as_utc(
                await self.hass.async_add_executor_job(
                    lambda: astral_dusk(observer, today, depression=6, tzinfo=tzinfo)
                )
            )
        except ValueError, AttributeError:
            raw_dusk = None

        visible_sunrise, visible_sunset = await self._async_get_visible_sun_events(today)

        resolved_sunrise = await self.hass.async_add_executor_job(
            lambda: resolve_anchor(
                sunrise_event,
                observer,
                today,
                offset_minutes=sunrise_offset,
                earliest=earliest_sunrise,
                latest=latest_sunrise,
                visible_sunrise=visible_sunrise,
                visible_sunset=visible_sunset,
                tz=tzinfo,
            )
        )
        resolved_sunset = await self.hass.async_add_executor_job(
            lambda: resolve_anchor(
                sunset_event,
                observer,
                today,
                offset_minutes=sunset_offset,
                earliest=earliest_sunset,
                latest=latest_sunset,
                visible_sunrise=visible_sunrise,
                visible_sunset=visible_sunset,
                tz=tzinfo,
            )
        )
        user_sunrise: datetime | None = dt_util.as_utc(resolved_sunrise) if resolved_sunrise is not None else None
        user_sunset: datetime | None = dt_util.as_utc(resolved_sunset) if resolved_sunset is not None else None

        limits = _daylight_limits_from_options(options)
        try:
            daylight_window_real = synthesize_daylight_window(
                raw_sunrise,
                raw_sunset,
                raw_dawn,
                raw_dusk,
                raw_solar_noon,
                noon_elevation_deg,
                limits,
            )
        except ValueError as exc:
            _LOGGER.warning(
                "Failed to synthesize daylight window for %s on %s: %s",
                self.entry_id,
                today,
                exc,
            )
            self._daylight_window_real = None
            self._daylight_window_user = None
            self._solar_events = None
            self.dispatcher.dispatch(
                SolarEventsRefreshed(
                    solar_events=None,
                    daylight_window_real=None,
                    daylight_window_user=None,
                )
            )
            self._schedule_next_midnight_refresh()
            return
        try:
            daylight_window_user = synthesize_daylight_window(
                user_sunrise,
                user_sunset,
                raw_dawn,
                raw_dusk,
                raw_solar_noon,
                noon_elevation_deg,
                limits,
            )
        except ValueError as exc:
            _LOGGER.warning(
                "Failed to synthesize user daylight window for %s on %s; using real daylight window: %s",
                self.entry_id,
                today,
                exc,
            )
            daylight_window_user = daylight_window_real

        self._daylight_window_real = daylight_window_real
        self._daylight_window_user = daylight_window_user

        if raw_dawn is None or raw_dusk is None or raw_solar_noon is None:
            self._solar_events = None
        else:
            self._solar_events = SolarEvents(
                dawn=raw_dawn,
                sunrise=user_sunrise,
                noon=raw_solar_noon,
                sunset=user_sunset,
                dusk=raw_dusk,
                raw_sunrise=raw_sunrise,
                raw_sunset=raw_sunset,
                visible_sunrise=visible_sunrise,
                visible_sunset=visible_sunset,
                morning_ramp_start=raw_dawn,
                morning_ramp_end=raw_sunrise,
                evening_ramp_start=raw_sunset,
                evening_ramp_end=raw_dusk,
            )

        self.dispatcher.dispatch(
            SolarEventsRefreshed(
                solar_events=self._solar_events,
                daylight_window_real=self._daylight_window_real,
                daylight_window_user=self._daylight_window_user,
            )
        )
        self._schedule_next_midnight_refresh()

    def _schedule_next_midnight_refresh(self) -> None:
        """Schedule the next solar events refresh at the next solar midnight."""
        if self._midnight_unsub is not None:
            self._midnight_unsub()
            self._midnight_unsub = None

        if self._solar_events is not None:
            target_time = self._solar_events.noon + timedelta(hours=12)
        else:
            target_time = dt_util.utcnow() + timedelta(hours=24)

        self._midnight_unsub = async_track_point_in_time(self.hass, self._async_midnight_refresh, target_time)

    @callback
    def _async_midnight_refresh(self, _now: datetime) -> None:
        """Trigger a solar events refresh at solar midnight."""
        self.hass.async_create_task(self._async_refresh_solar_events())

    async def _async_get_sun_elevation_deg(self, now: datetime) -> float:
        # 60 s TTL: per-tick callers (default tick = 90 s; manual refresh bursts
        # may fire several calls within seconds) reuse the same value instead
        # of re-running astral_elevation in an executor each time. Drift at
        # 60 s is well below the resolution of the brightness/CT curves.
        now_ts = now.timestamp()
        cached = self._sun_elevation_cache
        if cached is not None and now_ts - cached[0] < 60.0:
            return cached[1]
        location, _elevation = sun_helper.get_astral_location(self.hass)
        observer = location.observer
        elevation = await self.hass.async_add_executor_job(lambda: float(astral_elevation(observer, now)))
        self._sun_elevation_cache = (now_ts, elevation)
        return elevation

    async def async_get_current_sun_elevation_deg(self) -> float:
        return await self._async_get_sun_elevation_deg(dt_util.utcnow())

    async def async_get_current_adaptive_values(self, entity_id: str) -> AdaptiveValues | None:
        now = dt_util.utcnow()
        sun_elevation_deg = await self._async_get_sun_elevation_deg(now)
        sun_pos = self._safe_sun_position(now, self._solar_events, self._daylight_window_user)
        light = self._lights.get(entity_id)
        shared = SunTracker(self._get_curve_config()).compute_from_position(
            sun_pos, sun_elevation_deg, now=now, events=self._solar_events, daylight_window=self._daylight_window_user
        )
        if light is None:
            return shared
        return clamp_adaptive_values(
            shared,
            LightClamp(
                min_brightness=light.overrides.min_brightness,
                max_brightness=light.overrides.max_brightness,
                min_color_temp=light.overrides.min_color_temp,
                max_color_temp=light.overrides.max_color_temp,
            ),
        )

    async def _async_get_visible_sun_events(self, day: date) -> tuple[datetime | None, datetime | None]:
        try:
            location, _elevation = sun_helper.get_astral_location(self.hass)
            latitude = float(location.observer.latitude)
            longitude = float(location.observer.longitude)
            horizon = await get_horizon_cache(self.hass).async_get_horizon(latitude, longitude)
            visible = await self.hass.async_add_executor_job(
                lambda: visible_sun_events_from_horizon(
                    latitude=latitude,
                    longitude=longitude,
                    day=day,
                    timezone_name=str(location.timezone),
                    horizon=horizon,
                    step_seconds=60,
                )
            )
            return (
                dt_util.as_utc(visible.sunrise.visible_time) if visible.sunrise.visible_time is not None else None,
                dt_util.as_utc(visible.sunset.visible_time) if visible.sunset.visible_time is not None else None,
            )
        except HorizonError as exc:
            _LOGGER.debug("Visible sunrise/sunset unavailable for %s: %s", self.entry_id, exc)
            return None, None

    def get_curve_config(self) -> CurveConfig:
        return self._get_curve_config()

    def _get_curve_config(self) -> CurveConfig:
        options = self.entry.options
        return CurveConfig(
            min_color_temp=int(options.get(CONF_MIN_COLOR_TEMP, DEFAULT_MIN_COLOR_TEMP)),
            max_color_temp=int(options.get(CONF_MAX_COLOR_TEMP, DEFAULT_MAX_COLOR_TEMP)),
            min_brightness=int(options.get(CONF_MIN_BRIGHTNESS, DEFAULT_MIN_BRIGHTNESS)),
            max_brightness=int(options.get(CONF_MAX_BRIGHTNESS, DEFAULT_MAX_BRIGHTNESS)),
            sleep_color_temp=int(options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
            sleep_brightness=int(options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            brightness_mode=_coerce_brightness_mode(options.get(CONF_BRIGHTNESS_MODE, BrightnessMode.NATURAL)),
            color_mode=_coerce_color_mode(options.get(CONF_COLOR_MODE, DEFAULT_COLOR_MODE)),
        )

    def get_adapt_mode(self, entity_id: str) -> AdaptMode:
        """Return effective adapt mode for a light."""
        light = self._lights.get(entity_id)
        if light is not None and light.overrides.adapt_mode is not None:
            return light.overrides.adapt_mode
        return coerce_adapt_mode(self.entry.options.get(CONF_ADAPT_MODE, DEFAULT_ADAPT_MODE))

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
            adapt_mode=self.get_adapt_mode(entity_id),
            kelvin_to_rgb=_kelvin_to_rgb,
            sleep_mode=light.sleep_mode,
            sleep_brightness_pct=int(self.entry.options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            sleep_color_temp=int(self.entry.options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
            kelvin_clamp=self._kelvin_clamp_for(entity_id),
        ).with_transition(transition)

    def _start_timer(self) -> None:
        if self._interval_unsubscriber is not None:
            return
        interval_seconds = int(self.entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL))
        self._current_interval_seconds = interval_seconds
        self._interval_unsubscriber = async_track_time_interval(
            self.hass,
            self._async_handle_interval,
            timedelta(seconds=interval_seconds),
        )

    def _stop_timer(self) -> None:
        if self._interval_unsubscriber is not None:
            self._interval_unsubscriber()
            self._interval_unsubscriber = None
        self._current_interval_seconds = None

    def _update_timer(self) -> None:
        if self._active_lights:
            self._start_timer()
        else:
            self._stop_timer()

    def _on_controller_config_updated(self, _event: ControllerConfigUpdated) -> None:
        new_options = dict(self.entry.options)
        if new_options == self._last_options_snapshot:
            return
        self._last_options_snapshot = new_options
        self._invalidate_room_clamp_cache()
        self.hass.async_create_task(self._async_refresh_solar_events())
        new_interval = int(new_options.get(CONF_INTERVAL, DEFAULT_INTERVAL))
        if self._interval_unsubscriber is not None and new_interval != self._current_interval_seconds:
            self._stop_timer()
            self._start_timer()
        on_entity_ids = [eid for eid in self.managed_entity_ids if (light := self._lights.get(eid)) and light.is_on]
        if on_entity_ids:
            self.hass.async_create_task(self.async_refresh(on_entity_ids, transition_override=0))

    @callback
    def _on_registry_updated(self, _event: Event[Mapping[str, Any]]) -> None:
        self._invalidate_room_clamp_cache()

    def _invalidate_room_clamp_cache(self) -> None:
        self._room_clamp.invalidate()
        self._capability_lookup = None
        self._entity_ids_list = None

    def _kelvin_clamp_for(self, entity_id: str) -> tuple[int, int] | None:
        if not self.entry.options.get(CONF_ROOM_COLOR_NORMALIZATION, DEFAULT_ROOM_COLOR_NORMALIZATION):
            return None
        if self._capability_lookup is None:
            self._capability_lookup = {
                eid: light.capabilities for eid, light in self._lights.items() if light.capabilities is not None
            }
        if self._entity_ids_list is None:
            self._entity_ids_list = list(self._lights.keys())
        return self._room_clamp.clamp_for_light(self.hass, entity_id, self._entity_ids_list, self._capability_lookup)

    def _on_config_updated(self, event: ConfigUpdated) -> None:
        light = self._lights.get(event.entity_id)
        if light is None or not light.is_on:
            return
        self.hass.async_create_task(self.async_refresh([event.entity_id], transition_override=0))

    def _on_external_turn_on_detected(self, event: ExternalTurnOnDetected) -> None:
        light = self._lights.get(event.entity_id)
        if light is None:
            return
        decision = classify_external_turn_on(event.attributes, light.last_applied_attrs)
        if decision.brightness_manual or decision.color_manual:
            _LOGGER.debug(
                "external turn-on: %s classified as manual (brightness=%s color=%s context=%s)",
                event.entity_id,
                decision.brightness_manual,
                decision.color_manual,
                event.context_id,
            )
            light.mark_manual(brightness=decision.brightness_manual, color=decision.color_manual)
            self._notify_manual_state_listeners()
        else:
            _LOGGER.debug(
                "external turn-on: %s classified as non-manual — applying adaptive values (context=%s)",
                event.entity_id,
                event.context_id,
            )
        self.hass.async_create_task(self.async_refresh([event.entity_id], transition_override=0))

    def _on_controller_tick(self, event: ControllerTick) -> None:
        for entity_id, light in self._lights.items():
            if not light.is_on:
                continue
            self.hass.async_create_task(self._async_apply_tick(entity_id, light, event))

    async def _async_apply_tick(self, entity_id: str, light: ManagedLight, tick: ControllerTick) -> None:
        if not self._is_enabled(entity_id):
            return
        if light.is_transitioning(tick.now):
            _LOGGER.debug("tick: skipping %s — still transitioning from previous turn-on", entity_id)
            return
        caps = light.capabilities
        if caps is None:
            caps = await light.async_fetch_capabilities(self.hass)
        if caps is None:
            return
        shared = tick.shared_adaptive_values
        if shared is None:
            shared = SunTracker(self._get_curve_config()).compute_from_position(
                tick.sun_position,
                tick.sun_elevation_deg,
                now=tick.now,
                events=tick.solar_events,
                daylight_window=tick.daylight_window_user,
            )
        adaptive_values = clamp_adaptive_values(
            shared,
            LightClamp(
                min_brightness=light.overrides.min_brightness,
                max_brightness=light.overrides.max_brightness,
                min_color_temp=light.overrides.min_color_temp,
                max_color_temp=light.overrides.max_color_temp,
            ),
        )
        light.record_compute_inputs(adaptive_values, self._kelvin_clamp_for(entity_id))
        decision = self._build_decision(
            entity_id=entity_id,
            light=light,
            adaptive_values=adaptive_values,
            transition=tick.transition,
        )
        if decision.has_changes and not light.matches_last_applied(decision.service_data):
            await self.light_controller.async_apply(decision)
            light.record_applied(decision.service_data)
            light.mark_transition(tick.now, tick.transition, TRANSITION_SAFETY_MARGIN_S)
        else:
            _LOGGER.debug(
                "tick: skipping %s — no change or already applied (has_changes=%s)",
                entity_id,
                decision.has_changes,
            )

    async def async_compute_adaptive_patch(self, entity_id: str) -> dict[str, object] | None:
        """Compute the current adaptive light.turn_on patch for one managed light."""
        light = self._lights.get(entity_id)
        if light is None:
            return None

        if not self._is_enabled(entity_id):
            return None

        if light.capabilities is None:
            await light.async_fetch_capabilities(self.hass)

        now = dt_util.utcnow()
        sun_elevation_deg = await self._async_get_sun_elevation_deg(now)
        sun_pos = self._safe_sun_position(now, self._solar_events, self._daylight_window_user)
        shared_values = SunTracker(self._get_curve_config()).compute_from_position(
            sun_pos, sun_elevation_deg, now=now, events=self._solar_events, daylight_window=self._daylight_window_user
        )
        adaptive_values = clamp_adaptive_values(
            shared_values,
            LightClamp(
                min_brightness=light.overrides.min_brightness,
                max_brightness=light.overrides.max_brightness,
                min_color_temp=light.overrides.min_color_temp,
                max_color_temp=light.overrides.max_color_temp,
            ),
        )
        kelvin_clamp = self._kelvin_clamp_for(entity_id)
        light.record_compute_inputs(adaptive_values, kelvin_clamp)
        return light.build_turn_on_patch(
            adapt_mode=self.get_adapt_mode(entity_id),
            adaptive_values=adaptive_values,
            sleep_brightness_pct=int(self.entry.options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            sleep_color_temp=int(self.entry.options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
            kelvin_to_rgb=_kelvin_to_rgb,
            kelvin_clamp=kelvin_clamp,
        )

    def _get_light_owners(self) -> dict[str, str]:
        store = self.hass.data.setdefault(DOMAIN, {})
        owners = store.setdefault("light_owners", {})
        return owners if isinstance(owners, dict) else {}

    def _register_light_owner(self, entity_id: str) -> None:
        owners = self._get_light_owners()
        existing_entry_id = owners.get(entity_id)
        if existing_entry_id is not None and existing_entry_id != self.entry_id:
            _LOGGER.warning(
                "Light owner collision for %s: existing=%s new=%s",
                entity_id,
                existing_entry_id,
                self.entry_id,
            )
        owners[entity_id] = self.entry_id

    def _clear_owned_light_owners(self, entity_ids: list[str]) -> None:
        owners = self._get_light_owners()
        for entity_id in entity_ids:
            if owners.get(entity_id) == self.entry_id:
                owners.pop(entity_id, None)

    @callback
    def _async_handle_interval(self, now: datetime) -> None:
        """Compute solar events and fire a ControllerTick."""

        async def _fire() -> None:
            transition = int(self.entry.options.get(CONF_TRANSITION, DEFAULT_TRANSITION))
            sun_pos = self._safe_sun_position(now, self._solar_events, self._daylight_window_user)
            sun_elevation_deg = await self._async_get_sun_elevation_deg(now)
            shared_values = SunTracker(self._get_curve_config()).compute_from_position(
                sun_pos,
                sun_elevation_deg,
                now=now,
                events=self._solar_events,
                daylight_window=self._daylight_window_user,
            )
            self.dispatcher.dispatch(
                ControllerTick(
                    now=now,
                    solar_events=self._solar_events,
                    transition=transition,
                    sun_position=sun_pos,
                    sun_elevation_deg=sun_elevation_deg,
                    daylight_window_real=self._daylight_window_real,
                    daylight_window_user=self._daylight_window_user,
                    shared_adaptive_values=shared_values,
                )
            )

        self.hass.async_create_task(_fire())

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
        self._invalidate_room_clamp_cache()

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

        context_id = event.context.id if event.context else ""
        if old_state_str == "off" and new_state_str == "on" and not is_al_context(self.hass, context_id):
            self.dispatcher.dispatch(
                ExternalTurnOnDetected(
                    entity_id=entity_id,
                    attributes=dict(attributes),
                    context_id=context_id,
                )
            )

    def handle_manual_service_call_for_entity(
        self,
        entity_id: str,
        *,
        context_id: str,
        has_brightness: bool,
        has_color: bool,
    ) -> bool:
        """
        Apply a (pre-parsed, pre-expanded) manual light.turn_on call to one owned light.

        Called by the shared service-call dispatcher (interceptor.py) for each leaf
        entity_id this controller owns. Returns True if the call touched a managed
        light (so the dispatcher knows to flush manual-state listeners afterwards).
        """
        light = self._lights.get(entity_id)
        if light is None:
            return False
        light_was_on = light.is_on
        info = ServiceCallInfo(
            context_id=context_id,
            entity_id=entity_id,
            has_brightness=has_brightness,
            has_color=has_color,
            light_was_on=light_was_on,
        )
        light.handle_manual_service_call(info, self.get_adapt_mode(entity_id))
        _LOGGER.debug(
            "manual: %s turn-on detected (was_on=%s brightness=%s color=%s context=%s) — manual state now brightness=%s color=%s",
            entity_id,
            light_was_on,
            has_brightness,
            has_color,
            context_id,
            light.manual.brightness_manual,
            light.manual.color_manual,
        )
        self.dispatcher.dispatch(
            ManualServiceCall(
                entity_id=entity_id,
                context_id=context_id,
                has_brightness=has_brightness,
                has_color=has_color,
                light_was_on=light_was_on,
            )
        )
        return True

    def notify_manual_state_listeners(self) -> None:
        """Public entry point for the shared dispatcher to flush manual-state listeners."""
        self._notify_manual_state_listeners()

    @property
    def controller_name(self) -> str:
        return self.entry.title or self.entry_id


def _coerce_brightness_mode(value: object) -> Literal["natural", "linear", "tanh", "circadian"]:
    raw = value.value if isinstance(value, BrightnessMode) else str(value)
    if raw == BrightnessMode.LINEAR:
        return "linear"
    if raw == BrightnessMode.TANH:
        return "tanh"
    if raw == BrightnessMode.CIRCADIAN:
        return "circadian"
    return "natural"


def _coerce_color_mode(value: object) -> Literal["elevation", "circadian"]:
    raw = value.value if isinstance(value, ColorTemperatureMode) else str(value)
    if raw == ColorTemperatureMode.ELEVATION:
        return "elevation"
    return "circadian"


def _coerce_sun_event(value: object, default: SunEventId) -> SunEventId:
    if isinstance(value, SunEventId):
        return value
    if value is None:
        return default
    try:
        return SunEventId(str(value))
    except ValueError:
        return default


def _coerce_optional_time(value: object) -> time | None:
    if value is None or value == "":
        return None
    if isinstance(value, time):
        return value
    try:
        return time.fromisoformat(str(value))
    except ValueError:
        return None


def _daylight_duration_from_options(options: Mapping[str, object], key: str, default: timedelta) -> timedelta:
    value = options.get(key, default)
    if isinstance(value, timedelta):
        return value
    if isinstance(value, dict):
        try:
            return timedelta(
                hours=float(value.get("hours", 0) or 0),
                minutes=float(value.get("minutes", 0) or 0),
                seconds=float(value.get("seconds", 0) or 0),
            )
        except TypeError, ValueError:
            return default
    if not isinstance(value, int | float | str):
        return default
    try:
        return timedelta(minutes=float(value))
    except TypeError, ValueError:
        return default


def _daylight_limits_from_options(options: Mapping[str, object]) -> DaylightLimitsConfig:
    return DaylightLimitsConfig(
        daylight_min=_daylight_duration_from_options(options, CONF_DAYLIGHT_MIN, DEFAULT_DAYLIGHT_MIN),
        daylight_max=_daylight_duration_from_options(options, CONF_DAYLIGHT_MAX, DEFAULT_DAYLIGHT_MAX),
        morning_ramp_min=_daylight_duration_from_options(options, CONF_MORNING_RAMP_MIN, DEFAULT_MORNING_RAMP_MIN),
        morning_ramp_max=_daylight_duration_from_options(options, CONF_MORNING_RAMP_MAX, DEFAULT_MORNING_RAMP_MAX),
        evening_ramp_min=_daylight_duration_from_options(options, CONF_EVENING_RAMP_MIN, DEFAULT_EVENING_RAMP_MIN),
        evening_ramp_max=_daylight_duration_from_options(options, CONF_EVENING_RAMP_MAX, DEFAULT_EVENING_RAMP_MAX),
    )
