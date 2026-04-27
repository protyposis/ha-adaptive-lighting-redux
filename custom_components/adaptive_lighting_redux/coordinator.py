"""Adaptive Lighting coordinator for one config entry."""

# pyright: reportMissingImports=false
from __future__ import annotations

import contextlib
import logging
from datetime import date, datetime, timedelta
from typing import Any, Literal

from astral.sun import sun
from homeassistant.config_entries import ConfigEntry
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
from .capability_checker import CapabilityChecker, LightCapabilities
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
    CONF_OVERRIDE_ADAPT_MODE,
    CONF_OVERRIDE_MAX_BRIGHTNESS,
    CONF_OVERRIDE_MAX_COLOR_TEMP,
    CONF_OVERRIDE_MIN_BRIGHTNESS,
    CONF_OVERRIDE_MIN_COLOR_TEMP,
    CONF_PROFILE_NAME,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_OFFSET,
    CONF_SUNSET_OFFSET,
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
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    BrightnessMode,
    WorkaroundType,
)
from .hass_utils import setup_service_call_interceptor
from .light_controller import LightController
from .manual_control import ManualControlTracker, ManualState, ServiceCallInfo
from .sun_tracker import AdaptiveValues, SolarEvents, SunConfig, SunTracker

_LOGGER = logging.getLogger(__name__)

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

        self.capability_checker = CapabilityChecker()
        self.manual_tracker = ManualControlTracker()
        self.adaptation_engine = AdaptationEngine()
        self.light_controller = LightController(hass)

        self._lights: dict[str, dict[str, Any]] = {}
        self._sleep_modes: dict[str, bool] = {}
        self._state_unsubscribers: dict[str, Any] = {}
        self._interval_unsubscriber: Any = None
        self._service_call_unsubscriber: Any = None
        self._intercept_unsubscribers: list[Any] = []
        self._manual_state_listeners: list[Any] = []

    @property
    def entry_id(self) -> str:
        """Return the config entry ID."""
        return self.entry.entry_id

    @property
    def managed_entity_ids(self) -> list[str]:
        """Return managed light entity IDs."""
        return list(self._lights)

    async def async_setup(self) -> None:
        """Initialize subentries, listeners, timer, and services."""
        for subentry in self.entry.subentries.values():
            if getattr(subentry, "subentry_type", None) != SUBENTRY_TYPE_LIGHT:
                continue
            await self.async_add_light(subentry, refresh=False)

        interval_seconds = int(self.entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL))
        self._interval_unsubscriber = async_track_time_interval(
            self.hass,
            self._async_handle_interval,
            timedelta(seconds=interval_seconds),
        )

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

        from .services import async_setup_services

        await async_setup_services(self.hass, self)

    async def async_unload(self) -> None:
        """Cancel timers, listeners, and services."""
        if self._interval_unsubscriber is not None:
            self._interval_unsubscriber()
            self._interval_unsubscriber = None

        if self._service_call_unsubscriber is not None:
            self._service_call_unsubscriber()
            self._service_call_unsubscriber = None

        for unsub in self._intercept_unsubscribers:
            unsub()
        self._intercept_unsubscribers.clear()

        for unsub in self._state_unsubscribers.values():
            unsub()
        self._state_unsubscribers.clear()

        from .services import _async_remove_coordinator, async_unload_services

        if _async_remove_coordinator(self.hass, self):
            await async_unload_services(self.hass)

    def async_add_manual_state_listener(self, listener: Any) -> Any:
        """Register a callback invoked whenever manual state changes.

        Returns an unsubscribe callable.
        """
        self._manual_state_listeners.append(listener)

        def _remove() -> None:
            with contextlib.suppress(ValueError):
                self._manual_state_listeners.remove(listener)

        return _remove

    def _notify_manual_state_listeners(self) -> None:
        for listener in self._manual_state_listeners:
            listener()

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

        targets = entity_ids or self.managed_entity_ids
        for entity_id in targets:
            if entity_id not in self._lights:
                continue

            state = self.hass.states.get(entity_id)
            if state is None or state.state != STATE_ON:
                continue

            capabilities = await self._get_capabilities(entity_id, state)
            if capabilities is None:
                continue

            tracker = SunTracker(self._get_sun_config(entity_id))
            adaptive_values = tracker.compute(now, today_events)
            decision = self._build_decision(
                entity_id=entity_id,
                capabilities=capabilities,
                adaptive_values=adaptive_values,
                transition=transition,
            )
            if decision.has_changes:
                await self.light_controller.async_apply(decision)

    async def async_add_light(self, subentry: Any, refresh: bool = True) -> None:
        """Add a new light subentry at runtime."""
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
        if not entity_id:
            return

        self._lights[entity_id] = dict(subentry.data)
        self._sleep_modes.setdefault(entity_id, False)

        workaround = WorkaroundType(self._lights[entity_id].get(CONF_WORKAROUND, WorkaroundType.NONE))
        self.light_controller.set_workaround(entity_id, workaround)

        if entity_id in self._state_unsubscribers:
            self._state_unsubscribers[entity_id]()
        self._state_unsubscribers[entity_id] = async_track_state_change_event(
            self.hass,
            [entity_id],
            self._async_handle_state_change,
        )

        state = self.hass.states.get(entity_id)
        if state is not None:
            self.capability_checker.update_from_attributes(entity_id, state.attributes)

        if refresh:
            await self.async_refresh([entity_id], transition_override=0)

    async def async_remove_light(self, entity_id: str) -> None:
        """Remove a managed light at runtime."""
        unsub = self._state_unsubscribers.pop(entity_id, None)
        if unsub is not None:
            unsub()

        self._lights.pop(entity_id, None)
        self._sleep_modes.pop(entity_id, None)
        self.capability_checker.remove(entity_id)
        self.light_controller.remove_workaround(entity_id)

    async def async_set_manual_control(self, entity_ids: list[str], manual_control: bool) -> None:
        """Set or clear manual control flags for target lights."""
        for entity_id in entity_ids:
            if entity_id not in self._lights:
                continue
            if manual_control:
                self.manual_tracker.mark(entity_id, brightness=True, color=True)
            else:
                self.manual_tracker.reset(entity_id)
        self._notify_manual_state_listeners()

    async def set_sleep_mode(self, entity_id: str, enabled: bool) -> None:
        """Set sleep mode for a specific light and apply immediately."""
        if entity_id not in self._lights:
            return
        self._sleep_modes[entity_id] = enabled
        await self.async_refresh([entity_id])

    def _get_solar_events(self) -> SolarEvents | None:
        """Build today's solar events from Home Assistant's astral location."""
        try:
            location, _elevation = sun_helper.get_astral_location(self.hass)
            solar = sun(location.observer, date=date.today(), tzinfo=location.timezone)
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
            )
        except Exception:
            _LOGGER.exception("Failed to compute solar events for %s", self.entry_id)
            return None

    def _get_sun_config(self, entity_id: str) -> SunConfig:
        """Return effective sun config for a light."""
        options = self.entry.options
        overrides = self._lights.get(entity_id, {})
        return SunConfig(
            min_color_temp=int(
                overrides.get(
                    CONF_OVERRIDE_MIN_COLOR_TEMP,
                    options.get(CONF_MIN_COLOR_TEMP, DEFAULT_MIN_COLOR_TEMP),
                )
            ),
            max_color_temp=int(
                overrides.get(
                    CONF_OVERRIDE_MAX_COLOR_TEMP,
                    options.get(CONF_MAX_COLOR_TEMP, DEFAULT_MAX_COLOR_TEMP),
                )
            ),
            min_brightness=int(
                overrides.get(
                    CONF_OVERRIDE_MIN_BRIGHTNESS,
                    options.get(CONF_MIN_BRIGHTNESS, DEFAULT_MIN_BRIGHTNESS),
                )
            ),
            max_brightness=int(
                overrides.get(
                    CONF_OVERRIDE_MAX_BRIGHTNESS,
                    options.get(CONF_MAX_BRIGHTNESS, DEFAULT_MAX_BRIGHTNESS),
                )
            ),
            sleep_color_temp=int(options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
            sleep_brightness=int(options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            sunrise_offset_minutes=int(options.get(CONF_SUNRISE_OFFSET, DEFAULT_SUNRISE_OFFSET)),
            sunset_offset_minutes=int(options.get(CONF_SUNSET_OFFSET, DEFAULT_SUNSET_OFFSET)),
            brightness_mode=_coerce_brightness_mode(options.get(CONF_BRIGHTNESS_MODE, BrightnessMode.DEFAULT)),
        )

    def _get_adapt_mode(self, entity_id: str) -> AdaptMode:
        """Return effective adapt mode for a light."""
        override = self._lights.get(entity_id, {}).get(CONF_OVERRIDE_ADAPT_MODE)
        if override:
            return AdaptMode(override)
        return AdaptMode(self.entry.options.get(CONF_ADAPT_MODE, DEFAULT_ADAPT_MODE))

    async def _get_capabilities(self, entity_id: str, state: State) -> LightCapabilities | None:
        """Get cached or fetched light capabilities."""
        capabilities = self.capability_checker.get_cached(entity_id)
        if capabilities is not None:
            return capabilities
        self.capability_checker.update_from_attributes(entity_id, state.attributes)
        return await self.capability_checker.async_fetch(self.hass, entity_id)

    def _build_decision(
        self,
        *,
        entity_id: str,
        capabilities: LightCapabilities,
        adaptive_values: AdaptiveValues,
        transition: int,
    ) -> AdaptationDecision:
        """Create an adaptation decision for one light."""
        manual_state: ManualState = self.manual_tracker.get_state(entity_id)
        _ = manual_state
        return self.adaptation_engine.compute(
            entity_id=entity_id,
            adaptive_values=adaptive_values,
            capabilities=capabilities,
            manual_tracker=self.manual_tracker,
            adapt_mode=self._get_adapt_mode(entity_id),
            sleep_mode=self._sleep_modes.get(entity_id, False),
            sleep_brightness_pct=int(self.entry.options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            sleep_color_temp=int(self.entry.options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
        ).with_transition(transition)

    @callback
    def _async_handle_interval(self, _now: datetime) -> None:
        """Run periodic refresh."""
        self.hass.async_create_task(self.async_refresh())

    async def _async_intercept_turn_on(self, call: ServiceCall, data: dict[str, Any]) -> None:
        context_id: str = call.context.id if call.context else ""
        if context_id.startswith(AL_CONTEXT_ID_PREFIX):
            return

        raw_entity_id = data.get(ATTR_ENTITY_ID)
        if raw_entity_id is None:
            return
        entity_ids: list[str] = [raw_entity_id] if isinstance(raw_entity_id, str) else list(raw_entity_id)

        today_events = await self.hass.async_add_executor_job(self._get_solar_events)
        if today_events is None:
            return

        now = dt_util.utcnow()

        for entity_id in entity_ids:
            if entity_id not in self._lights:
                continue

            state = self.hass.states.get(entity_id)
            light_is_off = state is None or state.state != STATE_ON

            if not light_is_off:
                continue

            self.manual_tracker.reset(entity_id)

            capabilities = self.capability_checker.get_cached(entity_id)
            if capabilities is None:
                capabilities = await self.capability_checker.async_fetch(self.hass, entity_id)
            if capabilities is None:
                continue

            tracker = SunTracker(self._get_sun_config(entity_id))
            adaptive_values = tracker.compute(now, today_events)
            decision = self._build_decision(
                entity_id=entity_id,
                capabilities=capabilities,
                adaptive_values=adaptive_values,
                transition=0,
            )
            if not decision.has_changes:
                continue

            sd = decision.service_data
            params: dict[str, Any] = data.get("params", data)
            if capabilities.supports_brightness and "brightness" in sd:
                params["brightness"] = sd["brightness"]
            if capabilities.supports_color_temp and "color_temp_kelvin" in sd:
                params["color_temp_kelvin"] = sd["color_temp_kelvin"]
            params["transition"] = 0

            _LOGGER.debug(
                "Intercepted turn-on for %s, injecting adaptive values: brightness=%s color_temp_kelvin=%s",
                entity_id,
                sd.get("brightness"),
                sd.get("color_temp_kelvin"),
            )

    @callback
    def _async_handle_state_change(self, event: Event[EventStateChangedData]) -> None:
        """Update capabilities and trigger refresh on turn-on."""
        entity_id: str = event.data["entity_id"]
        old_state: State | None = event.data.get("old_state")
        new_state: State | None = event.data.get("new_state")
        if new_state is None:
            return

        self.capability_checker.update_from_attributes(entity_id, new_state.attributes)

        was_on = old_state is not None and old_state.state == STATE_ON
        if new_state.state == STATE_ON and not was_on:
            self.manual_tracker.reset(entity_id)
            self._notify_manual_state_listeners()

    @callback
    def _async_handle_service_call(self, event: Event[Any]) -> None:
        """Intercept light.turn_on service calls to detect manual control."""
        if event.data.get(ATTR_DOMAIN) != "light":
            return
        if event.data.get(ATTR_SERVICE) != SERVICE_TURN_ON:
            return

        context_id: str = event.context.id if event.context else ""
        if context_id.startswith(AL_CONTEXT_ID_PREFIX):
            return

        service_data: dict[str, Any] = event.data.get(ATTR_SERVICE_DATA) or {}
        has_brightness = "brightness" in service_data or "brightness_pct" in service_data
        has_color = any(attr in service_data for attr in _COLOR_ATTRS)

        raw_entity_id = service_data.get(ATTR_ENTITY_ID)
        if raw_entity_id is None:
            return
        entity_ids: list[str] = [raw_entity_id] if isinstance(raw_entity_id, str) else list(raw_entity_id)

        for entity_id in entity_ids:
            if entity_id not in self._lights:
                continue
            current = self.hass.states.get(entity_id)
            light_was_on = current is not None and current.state == STATE_ON
            info = ServiceCallInfo(
                context_id=context_id,
                entity_id=entity_id,
                has_brightness=has_brightness,
                has_color=has_color,
                light_was_on=light_was_on,
            )
            self.manual_tracker.process_service_call(info, self._get_adapt_mode(entity_id))
        self._notify_manual_state_listeners()

    @property
    def profile_name(self) -> str:
        """Return the display name for logging/debugging."""
        return str(self.entry.data.get(CONF_PROFILE_NAME, self.entry.title or self.entry_id))


def _coerce_brightness_mode(value: Any) -> Literal["default", "linear", "tanh"]:
    """Normalize the configured brightness mode to the SunConfig literal type."""
    raw = value.value if isinstance(value, BrightnessMode) else str(value)
    if raw == BrightnessMode.LINEAR:
        return "linear"
    if raw == BrightnessMode.TANH:
        return "tanh"
    return "default"
