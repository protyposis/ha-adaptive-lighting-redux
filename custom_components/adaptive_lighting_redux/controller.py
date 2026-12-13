"""Adaptive Lighting controller for one config entry."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from datetime import tzinfo as TzInfo
from typing import TYPE_CHECKING, Literal, Never
from zoneinfo import ZoneInfo

from astral.sun import dawn as astral_dawn
from astral.sun import dusk as astral_dusk
from astral.sun import elevation as astral_elevation
from astral.sun import noon as astral_noon
from astral.sun import sunrise as astral_sunrise
from astral.sun import sunset as astral_sunset
from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, EVENT_HOMEASSISTANT_STARTED, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.area_registry import EVENT_AREA_REGISTRY_UPDATED
from homeassistant.helpers.device_registry import EVENT_DEVICE_REGISTRY_UPDATED
from homeassistant.helpers.entity_registry import EVENT_ENTITY_REGISTRY_UPDATED
from homeassistant.helpers.event import (
    async_track_point_in_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.color import color_temperature_to_rgb as _ha_kelvin_to_rgb

from .adaptation_engine import AdaptationDecision, AdaptationEngine
from .area_resolver import RoomClampCalculator
from .capability_checker import LightCapabilities
from .const import (
    _UNSET,
    CONF_ADAPT_MODE,
    CONF_AUTO_SLEEP_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_COLOR_MODE,
    CONF_DAYLIGHT_MAX,
    CONF_DAYLIGHT_MIN,
    CONF_EVENING_RAMP_MAX,
    CONF_EVENING_RAMP_MIN,
    CONF_INTERVAL,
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
    CONF_SLEEP_TIME,
    CONF_SLEEP_TRANSITION,
    CONF_SUNRISE_EVENT,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_EVENT,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    CONF_TURN_ON_TRANSITION,
    CONF_WAKE_TIME,
    DEFAULT_ADAPT_MODE,
    DEFAULT_AUTO_SLEEP_MODE,
    DEFAULT_BRIGHTNESS_MODE,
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
    WorkaroundType,
    coerce_adapt_mode,
)
from .context import consume_intercepted_turn_on, is_alx_context
from .daylight_control import (
    BrightnessRampOverrides,
    DaylightLimitsConfig,
    DaylightWindow,
    apply_brightness_ramp_overrides,
    synthesize_daylight_window,
)
from .dispatcher import (
    AdaptiveValuesUpdated,
    ConfigUpdated,
    ControllerConfigUpdated,
    ControllerEnabledChanged,
    ControllerSuspensionChanged,
    ControllerTick,
    Dispatcher,
    ExternalTurnOnDetected,
    LightStateChanged,
    ManualStateChanged,
    ManualTransition,
    ScheduleOverrideChanged,
    SleepModeChanged,
)
from .event_resolver import resolve_anchor
from .external_turn_on import classify_external_turn_on
from .group_expansion import expand_light_groups
from .hass_utils import get_solar_observer
from .horizon import (
    HorizonError,
    visible_sun_events_from_horizon,
)
from .horizon_cache import get_horizon_cache, teardown_horizon_cache
from .light_adapter import LightAdapter
from .light_workarounds import resolve_workaround_type
from .managed_light import ManagedLight, from_subentry
from .manual_control import ManualControlTracker, ServiceCallInfo
from .services._targets import _async_remove_controller, async_add_controller
from .sun_events import SunEventId
from .sun_tracker import AdaptiveValues, CurveConfig, LightClamp, SolarEvents, SunTracker, clamp_adaptive_values
from .switch import is_adaptation_enabled, is_controller_enabled

if TYPE_CHECKING:
    from . import AdaptiveLightingConfigEntry

_LOGGER = logging.getLogger(__name__)

_SCHEDULE_OVERRIDE_STORAGE_VERSION = 1
_SCHEDULE_OVERRIDE_STORAGE_KEY_FMT = f"{DOMAIN}.schedule_override.{{entry_id}}"


type _EntityId = str
type _Unsub = Callable[[], None]
type _Sample = tuple[AdaptiveValues | None, bool | None]


def _kelvin_to_rgb(kelvin: int) -> tuple[int, int, int]:
    r, g, b = _ha_kelvin_to_rgb(kelvin)
    return (round(r), round(g), round(b))


# Suffixes for the controller-level adaptation-history diagnostic sensors. Kept here
# (not in sensor.py) so the controller can address them in the entity registry
# without importing the sensor module — sensor.py imports controller, not the
# reverse.
ADAPTATION_BRIGHTNESS_SENSOR_SUFFIX = "adaptation_brightness"
ADAPTATION_COLOR_TEMP_SENSOR_SUFFIX = "adaptation_color_temperature"
ADAPTATION_SENSOR_SUFFIXES: tuple[str, str] = (
    ADAPTATION_BRIGHTNESS_SENSOR_SUFFIX,
    ADAPTATION_COLOR_TEMP_SENSOR_SUFFIX,
)

# Shared adaptive values are recomputed once per bucket to avoid redundant
# work for rapid turn-ons and the duplicate compute on every tick.
_ADAPTIVE_VALUES_CACHE_BUCKET_SECONDS = 5


@dataclass(frozen=True, slots=True)
class RuntimeOptions:
    """Per-tick snapshot of controller-level options.

    Built once per `async_refresh` / `_async_apply_tick` to avoid N repeated
    dict lookups across N managed lights. All values are coerced to their
    final types at snapshot time so the per-light loop only does attribute
    reads.
    """

    transition: int
    adapt_mode_default: AdaptMode
    sleep_brightness_pct: int
    sleep_color_temp: int
    curve_config: CurveConfig


@dataclass(frozen=True)
class ScheduleOverride:
    wake_time: time | None
    sleep_time: time | None
    auto_sleep_mode: bool = False


@dataclass(frozen=True)
class SolarGeometry:
    events: SolarEvents | None = None
    real_window: DaylightWindow | None = None
    user_window: DaylightWindow | None = None


@dataclass
class _PreviewFrame:
    at: datetime
    sample: _Sample | None = None


@dataclass
class _Preview:
    targets: set[str]
    frame: _PreviewFrame
    solar_by_day: dict[date, SolarGeometry] = field(default_factory=dict)
    sample_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class Controller:
    """Wire HA runtime to the pure-Python adaptive lighting modules."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: AdaptiveLightingConfigEntry,
        *,
        adaptation_clock: Callable[[], datetime] = dt_util.utcnow,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.adaptation_clock = adaptation_clock
        self._preview: _Preview | None = None

        self.adaptation_engine = AdaptationEngine()
        self.light_controller = LightAdapter(hass)
        self.dispatcher = Dispatcher()
        self._room_clamp = RoomClampCalculator()

        self._lights: dict[_EntityId, ManagedLight] = {}
        self._active_lights: set[_EntityId] = set()
        self._subentry_ids: dict[_EntityId, str] = {}

        self._interval_unsubscriber: _Unsub | None = None
        self._current_interval_seconds: int | None = None
        self._last_options_snapshot: dict[str, object] = {}
        self._runtime_options: RuntimeOptions | None = None
        self._configured_schedule_times: tuple[time | None, time | None] | None = None
        self._solar_geometry = SolarGeometry()
        self._solar_lock = asyncio.Lock()
        self._horizon_subscription: tuple[tuple[float, float], _Unsub] | None = None
        self._horizon_refresh_task: asyncio.Task[None] | None = None
        self._midnight_unsub: _Unsub | None = None
        self._sun_elevation_cache: tuple[float, float] | None = None
        self._sun_position_cache: (
            tuple[tuple[datetime, SolarEvents | None, DaylightWindow | None], float | None] | None
        ) = None
        self._shared_adaptive_values_cache: tuple[datetime, AdaptiveValues | None] | None = None
        self._shared_adaptive_values_lock = asyncio.Lock()
        self._tz_cache: ZoneInfo | None = None
        self._dispatcher_unsubs: list[_Unsub] = []

        self._capability_lookup: dict[str, LightCapabilities] | None = None
        self._entity_ids_list: list[str] | None = None

        self._schedule_override: ScheduleOverride = ScheduleOverride(wake_time=None, sleep_time=None)
        self._schedule_lock = asyncio.Lock()
        self._schedule_timer_unsubs: list[_Unsub] = []
        self._override_store: Store[dict[str, str | bool | None]] = Store(
            hass,
            _SCHEDULE_OVERRIDE_STORAGE_VERSION,
            _SCHEDULE_OVERRIDE_STORAGE_KEY_FMT.format(entry_id=entry.entry_id),
        )

        self._adaptation_sensors_enabled: bool = False
        self._suspended: bool = False
        self._adaptation_sensor_unique_ids: frozenset[str] = frozenset(
            f"{entry.entry_id}_{suffix}" for suffix in ADAPTATION_SENSOR_SUFFIXES
        )

        # Registered by sensor.py / switch.py; called when new subentries arrive at runtime.
        self._new_subentry_handlers: list[Callable[[ConfigSubentry], None]] = []

    @property
    def entry_id(self) -> str:
        return self.entry.entry_id

    @property
    def is_suspended(self) -> bool:
        return self._suspended

    async def _enter_suspension(self) -> None:
        """Idempotently enter the suspended state (solar geometry unavailable)."""
        if self._suspended is True:
            return
        self._suspended = True
        self._invalidate_shared_adaptive_values_cache()
        _LOGGER.info("Adaptive lighting suspended: solar geometry unavailable")
        if self._interval_unsubscriber is not None:
            self._interval_unsubscriber()
            self._interval_unsubscriber = None
        self.dispatcher.dispatch(ControllerSuspensionChanged(entity_id=self.entry.entry_id, suspended=True))

    async def _exit_suspension(self) -> None:
        """Idempotently exit the suspended state (solar geometry available)."""
        if self._suspended is False:
            return
        self._suspended = False
        self._invalidate_shared_adaptive_values_cache()
        _LOGGER.info("Adaptive lighting resumed: solar geometry available")
        interval_seconds = int(self.entry.options.get(CONF_INTERVAL, DEFAULT_INTERVAL))
        self._current_interval_seconds = interval_seconds
        self._interval_unsubscriber = async_track_time_interval(
            self.hass,
            self._async_handle_interval,
            timedelta(seconds=interval_seconds),
        )
        self.dispatcher.dispatch(ControllerSuspensionChanged(entity_id=self.entry.entry_id, suspended=False))
        if self._adaptation_sensors_enabled:
            await self._async_seed_adaptive_values()
        on_entity_ids = [eid for eid in self.managed_entity_ids if (light := self._lights.get(eid)) and light.is_on]
        if on_entity_ids:
            await self.async_refresh(on_entity_ids, transition_override=0)

    async def _async_try_resume(self) -> None:
        if not self._suspended:
            return
        await self._async_refresh_solar_events()
        if self._solar_geometry.events is not None or self._solar_geometry.user_window is not None:
            await self._exit_suspension()

    async def _async_compute_shared_adaptive_values(
        self, now: datetime, runtime: RuntimeOptions, *, solar: SolarGeometry | None = None
    ) -> AdaptiveValues | None:
        """Single entry point for adaptive-value computation.

        Returns None when solar geometry is unavailable; callers must skip
        adaptation. Side effect: enters suspended state on first None outcome.
        """
        if self._suspended and solar is None:
            return None
        geometry = self._solar_geometry if solar is None else solar
        if geometry.events is None and geometry.user_window is None:
            if solar is None:
                await self._enter_suspension()
            return None
        try:
            sun_elevation_deg = await self._async_get_sun_elevation_deg(now)
        except (ValueError, RuntimeError) as exc:
            _LOGGER.debug("Elevation lookup failed: %s", exc)
            if solar is None:
                await self._enter_suspension()
            return None
        sun_pos = self._safe_sun_position(now, geometry.events, geometry.user_window)
        shared_values = SunTracker(runtime.curve_config).compute_from_position(
            sun_pos,
            sun_elevation_deg,
            now=now,
            events=geometry.events,
            daylight_window=geometry.user_window,
            brightness_overrides=self._brightness_overrides(now, geometry.user_window),
        )
        if shared_values is None and solar is None:
            await self._enter_suspension()
        return shared_values

    def _shared_adaptive_values_cache_bucket(self, now: datetime) -> datetime:
        bucket = _ADAPTIVE_VALUES_CACHE_BUCKET_SECONDS
        seconds = (now.second // bucket) * bucket
        return now.replace(second=seconds, microsecond=0)

    async def _async_get_shared_adaptive_values(self, now: datetime, runtime: RuntimeOptions) -> AdaptiveValues | None:
        bucket = self._shared_adaptive_values_cache_bucket(now)
        cached = self._shared_adaptive_values_cache
        if cached is not None and cached[0] == bucket:
            return cached[1]
        async with self._shared_adaptive_values_lock:
            cached = self._shared_adaptive_values_cache
            if cached is not None and cached[0] == bucket:
                return cached[1]
            shared_values = await self._async_compute_shared_adaptive_values(now, runtime)
            # shortcut: an overlapping settings change can leave this bucket stale; version it if users notice.
            self._shared_adaptive_values_cache = (bucket, shared_values)
            return shared_values

    def _invalidate_shared_adaptive_values_cache(self) -> None:
        self._shared_adaptive_values_cache = None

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
        self._dispatcher_unsubs.append(
            self.dispatcher.subscribe(ManualStateChanged, self._on_manual_state_changed_for_cancel)
        )
        self._dispatcher_unsubs.append(
            self.dispatcher.subscribe_schedule_override_changed(self._on_schedule_override_changed)
        )
        self._dispatcher_unsubs.append(
            self.dispatcher.subscribe(ControllerEnabledChanged, self._on_controller_enabled_changed)
        )

        # Invalidate the per-room CT clamp cache only when an HA registry actually
        # changes - never per tick. This keeps the per-tick cost at O(dict-lookup).
        # Cast each EventType (a str subclass) to str because EventType is invariant
        # in its data param; the three registry events have different payload types.
        self._dispatcher_unsubs.append(
            self.hass.bus.async_listen(str(EVENT_ENTITY_REGISTRY_UPDATED), self._on_registry_updated)
        )
        self._dispatcher_unsubs.append(
            self.hass.bus.async_listen(str(EVENT_DEVICE_REGISTRY_UPDATED), self._on_registry_updated)
        )
        self._dispatcher_unsubs.append(
            self.hass.bus.async_listen(str(EVENT_AREA_REGISTRY_UPDATED), self._on_registry_updated)
        )
        self._dispatcher_unsubs.append(
            self.hass.bus.async_listen(str(EVENT_ENTITY_REGISTRY_UPDATED), self._on_adaptation_sensor_registry_updated)
        )
        self._dispatcher_unsubs.append(
            self.hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, self._on_core_config_update)
        )
        self._dispatcher_unsubs.append(self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STARTED, self._on_hass_started))
        self._dispatcher_unsubs.append(self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._on_hass_stopped))

        async_add_controller(self.hass, self)

        await self._async_refresh_solar_events()
        await self._async_load_schedule_override()
        self._arm_schedule_timers()

        self._last_options_snapshot = dict(self.entry.options)

    async def async_setup_post_platforms(self) -> None:
        if self._refresh_adaptation_sensors_enabled():
            self._update_timer()
        await self._async_seed_adaptive_values()

    async def _async_seed_adaptive_values(self) -> None:
        if self._solar_geometry.events is None and self._solar_geometry.user_window is None:
            return
        now = self.adaptation_clock()
        runtime = self._snapshot_runtime_options()
        shared_values = await self._async_get_shared_adaptive_values(now, runtime)
        if shared_values is None:
            return
        self.dispatcher.dispatch(AdaptiveValuesUpdated(entity_id=self.entry.entry_id, adaptive_values=shared_values))

    async def async_unload(self) -> None:
        self._cancel_timers()
        await asyncio.gather(
            *[light.async_cancel_inflight() for light in self._lights.values()],
            return_exceptions=True,
        )
        _LOGGER.debug("Drained inflight tasks on %d managed lights during unload", len(self._lights))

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
            teardown_horizon_cache(self.hass)

    async def async_refresh(
        self, entity_ids: list[str] | None = None, *, transition_override: int | None = None
    ) -> None:
        """Compute and apply current adaptive values to managed lights."""
        wall_now = dt_util.utcnow()
        runtime = self._snapshot_runtime_options()
        transition = transition_override if transition_override is not None else runtime.transition
        targets = entity_ids or self.managed_entity_ids
        preview = self._preview
        preview_frame = preview.frame if preview is not None else None
        live_sample = (await self._async_sample(None)) if preview is None else None

        for entity_id in targets:
            light = self._lights.get(entity_id)
            if light is None or not light.is_on:
                continue
            if not self.is_enabled(entity_id):
                continue
            if self.hass.states.get(entity_id) is None:
                continue
            frame = preview_frame if preview is not None and entity_id in preview.targets else None
            if frame is None:
                if live_sample is None:
                    live_sample = await self._async_sample(None)
                values, sleep = live_sample
            else:
                values, sleep = frame.sample if frame.sample is not None else await self._async_sample(frame)
            if values is None:
                continue
            await self._async_apply_light(
                entity_id,
                light,
                shared=values,
                runtime=runtime,
                transition=transition,
                now=wall_now,
                preview_frame=frame,
                sleep_mode=sleep,
            )

    @callback
    def set_preview(self, entity_ids: list[str], at: datetime) -> None:
        if self.entry.state is not ConfigEntryState.LOADED or not is_controller_enabled(self.hass, self.entry_id):
            return
        targets = self._lights.keys() & entity_ids
        self._preview = _Preview(targets, _PreviewFrame(at)) if targets else None

    @callback
    def advance_preview(self, wall_now: datetime, at: datetime, transition: float) -> bool:
        preview = self._preview
        if preview is None:
            return False
        if preview.frame.at != at:
            preview.frame = _PreviewFrame(at)
        if not self._active_lights.isdisjoint(preview.targets):
            self._queue_tick(wall_now, preview.frame, transition_override=transition)
        return True

    @callback
    def clear_preview(self) -> set[str]:
        preview = self._preview
        if preview is None:
            return set()
        self._preview = None
        for entity_id in preview.targets:
            light = self._lights[entity_id]
            if light.is_on:
                light.cancel_inflight()
                light.invalidate_applied(brightness=True, color=True)
        return preview.targets

    def _preview_frame_for(self, entity_id: str) -> _PreviewFrame | None:
        preview = self._preview
        if preview is not None and entity_id in preview.targets:
            return preview.frame
        return None

    async def _async_sample(self, frame: _PreviewFrame | None) -> _Sample:
        if frame is None:
            values = await self._async_get_shared_adaptive_values(
                self.adaptation_clock(), self._snapshot_runtime_options()
            )
            return values, None

        preview = self._preview
        if preview is None or preview.frame is not frame:
            return None, None
        if frame.sample is not None:
            return frame.sample
        async with preview.sample_lock:
            if self._preview is not preview or preview.frame is not frame:
                return None, None
            if frame.sample is None:
                frame.sample = await self._async_compute_preview_sample(preview, frame)
            return frame.sample if self._preview is preview and preview.frame is frame else (None, None)

    async def _async_current_sample(self, entity_id: str) -> _Sample:
        frame = self._preview_frame_for(entity_id)
        sample = await self._async_sample(frame)
        current = self._preview_frame_for(entity_id)
        if current is frame:
            return sample
        # Try the latest frame once if playback advanced or expired during the lookup.
        sample = await self._async_sample(current)
        return sample if self._preview_frame_for(entity_id) is current else (None, None)

    async def _async_compute_preview_sample(self, preview: _Preview, frame: _PreviewFrame) -> _Sample:
        at = frame.at
        zone = self._get_tzinfo() or UTC
        day = at.astimezone(zone).date()
        solar = preview.solar_by_day.get(day)
        if solar is None:
            solar = await self._async_calculate_solar_geometry(day, zone)
            preview.solar_by_day[day] = solar
        if self._preview is not preview or preview.frame is not frame:
            return None, None
        values = await self._async_compute_shared_adaptive_values(at, self._snapshot_runtime_options(), solar=solar)
        if values is None or not self._auto_sleep_active():
            return values, None
        overrides = self._brightness_overrides(at, solar.user_window)
        if overrides is not None:
            morning, evening = overrides.morning_start, overrides.evening_end
            if morning is not None and evening is not None:
                if morning <= evening:
                    return values, not (morning <= at < evening)
                return values, evening <= at < morning
            if evening is not None and at >= evening:
                return values, True
            if morning is not None and at >= morning:
                return values, False
        return values, None

    async def _async_apply_light(
        self,
        entity_id: str,
        light: ManagedLight,
        *,
        shared: AdaptiveValues,
        runtime: RuntimeOptions,
        transition: float,
        now: datetime,
        preview_frame: _PreviewFrame | None = None,
        sleep_mode: bool | None = None,
    ) -> None:
        caps = light.capabilities
        if caps is None:
            caps = await light.async_fetch_capabilities(self.hass)
        if caps is None:
            return
        if self._lights.get(entity_id) is not light or not light.is_on or not self.is_enabled(entity_id):
            return
        if self._preview_frame_for(entity_id) is not preview_frame:
            return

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
            transition=transition,
            runtime=runtime,
            sleep_mode=sleep_mode,
        )
        if decision.has_changes and not light.matches_last_applied(decision.service_data):
            light.cancel_inflight()  # sync cancel — no await before create_task
            task = self.hass.async_create_task(
                self.light_controller.async_apply(decision),
                name=f"apply_{decision.entity_id}",
            )
            light.set_inflight_task(task)
            try:
                await task
            except asyncio.CancelledError:
                return  # superseded — skip record_applied and mark_transition
            light.record_applied(decision.service_data)
            light.mark_transition(now, transition, TRANSITION_SAFETY_MARGIN_S)
        elif not decision.has_changes:
            _LOGGER.debug("skipping %s — nothing to adapt", entity_id)
        else:
            _LOGGER.debug("skipping %s — values unchanged since last apply", entity_id)

    async def async_add_light(self, subentry: ConfigSubentry, refresh: bool = True) -> None:
        """Add a new light subentry at runtime."""
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
        if not entity_id:
            return

        light = from_subentry(subentry.data, entity_id)
        self._lights[entity_id] = light
        self._subentry_ids[entity_id] = subentry.subentry_id
        self._register_light_owner(entity_id)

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
        if self._preview is not None:
            self._preview.targets.discard(entity_id)
            if not self._preview.targets:
                self.clear_preview()
        if light is not None:
            light.cancel_inflight()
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

        self._invalidate_room_clamp_cache()
        self.dispatcher.dispatch(ConfigUpdated(entity_id=entity_id))

    async def async_set_manual_control(self, entity_ids: list[str], manual_control: bool) -> None:
        """Set or clear manual control flags for target lights."""
        for entity_id in expand_light_groups(self.hass, entity_ids):
            light = self._lights.get(entity_id)
            if light is None:
                continue
            if manual_control:
                changed = light.mark_manual(brightness=True, color=True)
                transition = ManualTransition.ACTIVATED if changed else ManualTransition.REFRESH
            else:
                changed = light.reset_manual()
                transition = ManualTransition.RESET if changed else ManualTransition.REFRESH
            self.dispatcher.dispatch(ManualStateChanged(entity_id=entity_id, transition=transition))

    async def async_set_schedule(
        self,
        *,
        wake_time: time | object | None = _UNSET,
        sleep_time: time | object | None = _UNSET,
        auto_sleep_mode: bool | None = None,
        permanent: bool = False,
    ) -> None:
        async with self._schedule_lock:
            if permanent:
                await self._async_set_schedule_permanent(
                    wake_time=wake_time,
                    sleep_time=sleep_time,
                    auto_sleep_mode=auto_sleep_mode,
                )
                return

            current = self._schedule_override
            new_wake = _resolve_clearable(wake_time, current.wake_time)
            new_sleep = _resolve_clearable(sleep_time, current.sleep_time)
            new_auto = current.auto_sleep_mode if auto_sleep_mode is None else auto_sleep_mode

            await self._async_update_schedule_override(
                replace(current, wake_time=new_wake, sleep_time=new_sleep, auto_sleep_mode=new_auto)
            )

    async def _async_set_schedule_permanent(
        self,
        *,
        wake_time: time | object | None,
        sleep_time: time | object | None,
        auto_sleep_mode: bool | None,
    ) -> None:
        """Write schedule values into entry.options. Clear matching overrides so the new permanent values take effect immediately."""
        new_options: dict[str, object] = dict(self.entry.options)

        if wake_time is not _UNSET:
            if wake_time is None:
                new_options.pop(CONF_WAKE_TIME, None)
            else:
                new_options[CONF_WAKE_TIME] = wake_time
        if sleep_time is not _UNSET:
            if sleep_time is None:
                new_options.pop(CONF_SLEEP_TIME, None)
            else:
                new_options[CONF_SLEEP_TIME] = sleep_time
        if auto_sleep_mode is not None:
            new_options[CONF_AUTO_SLEEP_MODE] = auto_sleep_mode

        # Clear matching overrides so the permanent value takes effect immediately
        # (rather than being shadowed by the in-memory override).
        cleared_override = self._schedule_override
        if wake_time is not _UNSET and cleared_override.wake_time is not None:
            cleared_override = replace(cleared_override, wake_time=None)
        if sleep_time is not _UNSET and cleared_override.sleep_time is not None:
            cleared_override = replace(cleared_override, sleep_time=None)
        if auto_sleep_mode is not None and cleared_override.auto_sleep_mode:
            cleared_override = replace(cleared_override, auto_sleep_mode=False)
        if cleared_override is not self._schedule_override:
            await self._async_update_schedule_override(cleared_override, arm_timers=False)

        self.hass.config_entries.async_update_entry(self.entry, options=new_options)
        self._invalidate_runtime_options_cache()
        self._invalidate_configured_schedule_times_cache()

    async def _async_update_schedule_override(self, new_override: ScheduleOverride, *, arm_timers: bool = True) -> None:
        if new_override == self._schedule_override:
            return
        await self._async_save_schedule_override(new_override)
        self._schedule_override = new_override
        self.dispatcher.publish_schedule_override_changed(ScheduleOverrideChanged(entity_id=self.entry_id))
        if arm_timers:
            self._arm_schedule_timers()

    async def _async_load_schedule_override(self) -> None:
        try:
            data = await self._override_store.async_load()
        except HomeAssistantError, ValueError, OSError:
            _LOGGER.exception("Failed to load schedule override for %s; starting empty", self.entry_id)
            return
        if not data:
            return
        try:
            wake_raw = data.get("wake_time")
            sleep_raw = data.get("sleep_time")
            auto = bool(data.get("auto_sleep_mode", False))
            self._schedule_override = ScheduleOverride(
                wake_time=time.fromisoformat(wake_raw) if isinstance(wake_raw, str) else None,
                sleep_time=time.fromisoformat(sleep_raw) if isinstance(sleep_raw, str) else None,
                auto_sleep_mode=auto,
            )
        except ValueError:
            _LOGGER.exception("Invalid schedule override payload for %s; ignoring", self.entry_id)

    async def _async_save_schedule_override(self, override: ScheduleOverride) -> None:
        payload: dict[str, str | bool | None] = {
            "wake_time": override.wake_time.isoformat() if override.wake_time is not None else None,
            "sleep_time": override.sleep_time.isoformat() if override.sleep_time is not None else None,
            "auto_sleep_mode": override.auto_sleep_mode,
        }
        await self._override_store.async_save(payload)

    async def _async_clear_schedule_boundary(self, expected: ScheduleOverride, *, morning: bool) -> None:
        async with self._schedule_lock:
            current = self._schedule_override
            if morning:
                if (current.wake_time, current.auto_sleep_mode) != (expected.wake_time, expected.auto_sleep_mode):
                    return
                updated = replace(current, wake_time=None, auto_sleep_mode=False)
            else:
                if current.sleep_time != expected.sleep_time:
                    return
                updated = replace(current, sleep_time=None)
            await self._async_update_schedule_override(updated)

    def _arm_schedule_timers(self) -> None:
        for unsub in self._schedule_timer_unsubs:
            unsub()
        self._schedule_timer_unsubs.clear()

        override = self._schedule_override
        now_utc = dt_util.utcnow()
        overrides = self._current_brightness_overrides(now_utc)

        auto_sleep_active = self._auto_sleep_active()
        if (
            (override.wake_time is not None or auto_sleep_active)
            and overrides is not None
            and overrides.morning_start is not None
        ):
            morning_start = overrides.morning_start
            while morning_start < now_utc:
                morning_start += timedelta(days=1)

            @callback
            def _on_morning_start(_now: datetime) -> None:
                if auto_sleep_active:
                    for eid in list(self._lights):
                        self.hass.async_create_task(self.set_sleep_mode(eid, False))
                current = self._schedule_override
                if current.wake_time is not None or current.auto_sleep_mode:
                    self.hass.async_create_task(self._async_clear_schedule_boundary(override, morning=True))

            self._schedule_timer_unsubs.append(async_track_point_in_time(self.hass, _on_morning_start, morning_start))

        if override.sleep_time is not None and overrides is not None and overrides.evening_start is not None:
            evening_start = overrides.evening_start
            while evening_start < now_utc:
                evening_start += timedelta(days=1)

            @callback
            def _on_sleep_clear(_now: datetime) -> None:
                self.hass.async_create_task(self._async_clear_schedule_boundary(override, morning=False))

            self._schedule_timer_unsubs.append(async_track_point_in_time(self.hass, _on_sleep_clear, evening_start))

        if auto_sleep_active and overrides is not None and overrides.evening_end is not None:
            evening_end_auto = overrides.evening_end
            while evening_end_auto < now_utc:
                evening_end_auto += timedelta(days=1)

            @callback
            def _on_auto_sleep_on(_now: datetime) -> None:
                for eid in list(self._lights):
                    self.hass.async_create_task(self.set_sleep_mode(eid, True))

            self._schedule_timer_unsubs.append(
                async_track_point_in_time(self.hass, _on_auto_sleep_on, evening_end_auto)
            )

    async def set_sleep_mode(self, entity_id: str, enabled: bool) -> None:
        """Set sleep mode for a specific light and apply immediately."""
        light = self._lights.get(entity_id)
        if light is None:
            return
        await light.async_cancel_inflight()
        light.handle_sleep_mode_changed(enabled)
        self.dispatcher.dispatch(SleepModeChanged(entity_id=entity_id, enabled=enabled))
        sleep_transition = int(self.entry.options.get(CONF_SLEEP_TRANSITION, DEFAULT_SLEEP_TRANSITION))
        await self.async_refresh([entity_id], transition_override=sleep_transition)

    def get_light(self, entity_id: str) -> ManagedLight | None:
        return self._lights.get(entity_id)

    def _safe_sun_position(
        self, now: datetime, events: SolarEvents | None, daylight_window: DaylightWindow | None = None
    ) -> float | None:
        cache_key = (now, events, daylight_window)
        cached = self._sun_position_cache
        if cached is not None and cached[0] == cache_key:
            return cached[1]
        sun_pos = SunTracker.sun_position(now, events, daylight_window)
        self._sun_position_cache = (cache_key, sun_pos)
        return sun_pos

    def _get_tzinfo(self) -> ZoneInfo | None:
        if self._tz_cache is not None:
            return self._tz_cache
        tz = self.hass.config.time_zone
        if isinstance(tz, str):
            self._tz_cache = ZoneInfo(tz)
        elif isinstance(tz, ZoneInfo):
            self._tz_cache = tz
        else:
            return None
        return self._tz_cache

    @callback
    def _on_core_config_update(self, _event: Event[Mapping[str, object]]) -> None:
        self._tz_cache = None
        self.hass.async_create_task(self._async_refresh_solar_events())
        self.hass.async_create_task(self._async_try_resume())

    @callback
    def _on_hass_started(self, _event: Event[Mapping[str, Never]]) -> None:
        self.hass.async_create_task(self._async_try_resume())

    @callback
    def _on_hass_stopped(self, _event: Event[Mapping[str, Never]]) -> None:
        self._cancel_timers()

    def _cancel_timers(self) -> None:
        """Cancel interval, midnight refresh, and schedule timers."""
        self._stop_timer()
        self.clear_preview()
        self._track_horizon(None)
        if self._horizon_refresh_task is not None:
            self._horizon_refresh_task.cancel()
            self._horizon_refresh_task = None
        if self._midnight_unsub is not None:
            self._midnight_unsub()
            self._midnight_unsub = None
        for unsub in self._schedule_timer_unsubs:
            unsub()
        self._schedule_timer_unsubs.clear()

    def is_enabled(self, entity_id: str) -> bool:
        """Return whether both adaptation switches are on for this light."""
        subentry_id = self._subentry_ids.get(entity_id, "")
        return is_adaptation_enabled(self.hass, self.entry_id, subentry_id)

    async def _astral_utc(self, fn: Callable[[], datetime]) -> datetime | None:
        try:
            return dt_util.as_utc(await self.hass.async_add_executor_job(fn))
        except ValueError, AttributeError:
            return None

    async def _async_refresh_solar_events(self) -> None:
        """Recompute solar events and daylight windows for today, then schedule next midnight refresh."""
        async with self._solar_lock:
            self._invalidate_shared_adaptive_values_cache()
            if (preview := self._preview) is not None:
                self._preview = _Preview(preview.targets, _PreviewFrame(preview.frame.at))
            zone = self._get_tzinfo() or UTC
            day = self.adaptation_clock().astimezone(zone).date()
            self._solar_geometry = await self._async_calculate_solar_geometry(day, zone)
            self._invalidate_shared_adaptive_values_cache()
            self._schedule_next_midnight_refresh()
            if (preview := self._preview) is not None:
                # A turn-on during the refresh may have used terrain fallback.
                if preview.solar_by_day or preview.sample_lock.locked():
                    self._preview = _Preview(preview.targets, _PreviewFrame(preview.frame.at))
                self.advance_preview(dt_util.utcnow(), preview.frame.at, transition=0)

    def _track_horizon(self, location: tuple[float, float] | None) -> None:
        if self._horizon_subscription is not None:
            previous, unsubscribe = self._horizon_subscription
            if previous == location:
                return
            unsubscribe()
            self._horizon_subscription = None
        if location is not None:
            unsubscribe = get_horizon_cache(self.hass).async_subscribe(*location, self._on_horizon_ready)
            self._horizon_subscription = (location, unsubscribe)

    @callback
    def _on_horizon_ready(self) -> None:
        if self._horizon_refresh_task is not None:
            self._horizon_refresh_task.cancel()
        self._horizon_refresh_task = self.hass.async_create_task(self._async_refresh_for_horizon())

    async def _async_refresh_for_horizon(self) -> None:
        await self._async_refresh_solar_events()
        if self._suspended and (
            self._solar_geometry.events is not None or self._solar_geometry.user_window is not None
        ):
            await self._exit_suspension()
            return
        if self._adaptation_sensors_enabled:
            await self._async_seed_adaptive_values()
        await self.async_refresh()

    async def _async_calculate_solar_geometry(self, today: date, tzinfo: TzInfo) -> SolarGeometry:
        """Calculate a day's solar geometry without publishing it as live state."""
        try:
            observer = get_solar_observer(self.hass)
        except ValueError:
            self._track_horizon(None)
            _LOGGER.debug("No location configured, solar events unavailable for %s", self.entry_id)
            return SolarGeometry()
        options = self.entry.options

        sunrise_event = _coerce_sun_event(options.get(CONF_SUNRISE_EVENT), DEFAULT_SUNRISE_EVENT)
        sunset_event = _coerce_sun_event(options.get(CONF_SUNSET_EVENT), DEFAULT_SUNSET_EVENT)
        sunrise_offset = int(options.get(CONF_SUNRISE_OFFSET_MINUTES, DEFAULT_OFFSET_MINUTES))
        sunset_offset = int(options.get(CONF_SUNSET_OFFSET_MINUTES, DEFAULT_OFFSET_MINUTES))

        visible_events = (SunEventId.VISIBLE_SUNRISE, SunEventId.VISIBLE_SUNSET)
        location = (
            (float(observer.latitude), float(observer.longitude))
            if sunrise_event in visible_events or sunset_event in visible_events
            else None
        )
        self._track_horizon(location)

        raw_dawn = await self._astral_utc(lambda: astral_dawn(observer, today, depression=6, tzinfo=tzinfo))
        raw_sunrise = await self._astral_utc(lambda: astral_sunrise(observer, today, tzinfo=tzinfo))

        raw_solar_noon = dt_util.as_utc(
            await self.hass.async_add_executor_job(lambda: astral_noon(observer, today, tzinfo=tzinfo))
        )
        noon_elevation_deg = float(
            # astral_elevation takes an absolute instant; raw_solar_noon is UTC.
            await self.hass.async_add_executor_job(lambda: astral_elevation(observer, raw_solar_noon))
        )

        raw_sunset = await self._astral_utc(lambda: astral_sunset(observer, today, tzinfo=tzinfo))
        raw_dusk = await self._astral_utc(lambda: astral_dusk(observer, today, depression=6, tzinfo=tzinfo))

        visible_sunrise = visible_sunset = None
        if location is not None:
            try:
                visible_sunrise, visible_sunset = await self._async_get_visible_sun_events(today, location)
            except HorizonError as exc:
                _LOGGER.debug("Using geometric solar events for %s on %s: %s", self.entry_id, today, exc)

        resolved_sunrise = await self.hass.async_add_executor_job(
            lambda: resolve_anchor(
                sunrise_event,
                observer,
                today,
                offset_minutes=sunrise_offset,
                visible_sunrise=visible_sunrise,
                visible_sunset=visible_sunset,
            )
        )
        resolved_sunset = await self.hass.async_add_executor_job(
            lambda: resolve_anchor(
                sunset_event,
                observer,
                today,
                offset_minutes=sunset_offset,
                visible_sunrise=visible_sunrise,
                visible_sunset=visible_sunset,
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
            return SolarGeometry()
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

        events = None
        if raw_dawn is not None and raw_dusk is not None and raw_solar_noon is not None:
            events = SolarEvents(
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

        return SolarGeometry(events, daylight_window_real, daylight_window_user)

    def _schedule_next_midnight_refresh(self) -> None:
        """Refresh when the configured local date changes."""
        if self._midnight_unsub is not None:
            self._midnight_unsub()
            self._midnight_unsub = None

        tzinfo = self._get_tzinfo() or UTC
        now_local = dt_util.now(tzinfo)
        next_day = now_local.date() + timedelta(days=1)
        target_local = datetime.combine(next_day, time.min, tzinfo=tzinfo)
        target_time = dt_util.as_utc(target_local)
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
        if cached is not None and abs(now_ts - cached[0]) < 60.0:
            return cached[1]
        observer = get_solar_observer(self.hass)
        # Astral elevation takes an absolute UTC instant.
        elevation = await self.hass.async_add_executor_job(lambda: float(astral_elevation(observer, now)))
        self._sun_elevation_cache = (now_ts, elevation)
        return elevation

    async def async_get_current_sun_elevation_deg(self) -> float:
        return await self._async_get_sun_elevation_deg(self.adaptation_clock())

    async def async_get_current_adaptive_values(self, entity_id: str) -> AdaptiveValues | None:
        light = self._lights.get(entity_id)
        shared, _ = await self._async_current_sample(entity_id)
        if light is None:
            return shared
        if shared is None:
            return None
        return clamp_adaptive_values(
            shared,
            LightClamp(
                min_brightness=light.overrides.min_brightness,
                max_brightness=light.overrides.max_brightness,
                min_color_temp=light.overrides.min_color_temp,
                max_color_temp=light.overrides.max_color_temp,
            ),
        )

    async def _async_get_visible_sun_events(
        self, day: date, location: tuple[float, float]
    ) -> tuple[datetime | None, datetime | None]:
        horizon = get_horizon_cache(self.hass).get_cached_horizon(*location)
        if horizon is None:
            return None, None
        latitude, longitude = location
        timezone_name = str(self.hass.config.time_zone)
        visible = await self.hass.async_add_executor_job(
            lambda: visible_sun_events_from_horizon(
                latitude=latitude,
                longitude=longitude,
                day=day,
                timezone_name=timezone_name,
                horizon=horizon,
                step_seconds=60,
            )
        )
        return (
            dt_util.as_utc(visible.sunrise.visible_time) if visible.sunrise.visible_time is not None else None,
            dt_util.as_utc(visible.sunset.visible_time) if visible.sunset.visible_time is not None else None,
        )

    def get_curve_config(self) -> CurveConfig:
        return self._snapshot_runtime_options().curve_config

    def _build_curve_config(self) -> CurveConfig:
        options = self.entry.options
        return CurveConfig(
            min_color_temp=int(options.get(CONF_MIN_COLOR_TEMP, DEFAULT_MIN_COLOR_TEMP)),
            max_color_temp=int(options.get(CONF_MAX_COLOR_TEMP, DEFAULT_MAX_COLOR_TEMP)),
            min_brightness=int(options.get(CONF_MIN_BRIGHTNESS, DEFAULT_MIN_BRIGHTNESS)),
            max_brightness=int(options.get(CONF_MAX_BRIGHTNESS, DEFAULT_MAX_BRIGHTNESS)),
            sleep_color_temp=int(options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
            sleep_brightness=int(options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            brightness_mode=_coerce_brightness_mode(options.get(CONF_BRIGHTNESS_MODE, DEFAULT_BRIGHTNESS_MODE)),
            color_mode=_coerce_color_mode(options.get(CONF_COLOR_MODE, DEFAULT_COLOR_MODE)),
        )

    def _snapshot_runtime_options(self) -> RuntimeOptions:
        if self._runtime_options is None:
            self._runtime_options = self._build_runtime_options()
        return self._runtime_options

    def _build_runtime_options(self) -> RuntimeOptions:
        options = self.entry.options
        return RuntimeOptions(
            transition=int(options.get(CONF_TRANSITION, DEFAULT_TRANSITION)),
            adapt_mode_default=coerce_adapt_mode(options.get(CONF_ADAPT_MODE, DEFAULT_ADAPT_MODE)),
            sleep_brightness_pct=int(options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            sleep_color_temp=int(options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
            curve_config=self._build_curve_config(),
        )

    def _invalidate_runtime_options_cache(self) -> None:
        self._runtime_options = None

    def _invalidate_configured_schedule_times_cache(self) -> None:
        self._configured_schedule_times = None

    def get_adapt_mode(self, entity_id: str) -> AdaptMode:
        """Return effective adapt mode for a light."""
        light = self._lights.get(entity_id)
        if light is not None and light.overrides.adapt_mode is not None:
            return light.overrides.adapt_mode
        return coerce_adapt_mode(self.entry.options.get(CONF_ADAPT_MODE, DEFAULT_ADAPT_MODE))

    def get_turn_on_transition(self, entity_id: str) -> float | None:
        """Return effective turn-on transition for a light, or None if not configured."""
        light = self._lights.get(entity_id)
        if light is not None and light.overrides.turn_on_transition_override:
            return light.overrides.turn_on_transition
        return self.entry.options.get(CONF_TURN_ON_TRANSITION)

    def _build_decision(
        self,
        *,
        entity_id: str,
        light: ManagedLight,
        adaptive_values: AdaptiveValues,
        transition: float,
        runtime: RuntimeOptions,
        sleep_mode: bool | None = None,
    ) -> AdaptationDecision:
        caps = light.capabilities
        if caps is None:
            return AdaptationDecision(entity_id=entity_id, service_data={})

        tracker = ManualControlTracker()
        tracker._states[entity_id] = light.manual

        adapt_mode = (
            light.overrides.adapt_mode if light.overrides.adapt_mode is not None else runtime.adapt_mode_default
        )
        return self.adaptation_engine.compute(
            entity_id=entity_id,
            adaptive_values=adaptive_values,
            capabilities=caps,
            manual_tracker=tracker,
            adapt_mode=adapt_mode,
            kelvin_to_rgb=_kelvin_to_rgb,
            sleep_mode=light.sleep_mode if sleep_mode is None else sleep_mode,
            sleep_brightness_pct=runtime.sleep_brightness_pct,
            sleep_color_temp=runtime.sleep_color_temp,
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
        # Stop the interval when nothing can use tick output. Active lights use
        # it for periodic adaptation only while the controller is enabled;
        # optional controller-level adaptation value sensors use it for
        # AdaptiveValuesUpdated even when adaptation is disabled. Re-enabling
        # adapts immediately in _on_controller_enabled_changed.
        needs_timer = self._adaptation_sensors_enabled or (
            bool(self._active_lights) and is_controller_enabled(self.hass, self.entry_id)
        )
        if needs_timer:
            self._start_timer()
        else:
            self._stop_timer()

    def _refresh_adaptation_sensors_enabled(self) -> bool:
        registry = er.async_get(self.hass)
        enabled = any(
            (entry := registry.async_get_entity_id("sensor", DOMAIN, unique_id)) is not None
            and (reg_entry := registry.async_get(entry)) is not None
            and not reg_entry.disabled
            for unique_id in self._adaptation_sensor_unique_ids
        )
        changed = enabled != self._adaptation_sensors_enabled
        self._adaptation_sensors_enabled = enabled
        return changed

    @callback
    def _on_adaptation_sensor_registry_updated(self, event: Event[Mapping[str, object]]) -> None:
        if event.data.get("action") != "update":
            return
        entity_id = event.data.get("entity_id")
        if not isinstance(entity_id, str):
            return
        registry = er.async_get(self.hass)
        reg_entry = registry.async_get(entity_id)
        if reg_entry is None or reg_entry.unique_id not in self._adaptation_sensor_unique_ids:
            return
        changes = event.data.get("changes")
        if not isinstance(changes, Mapping) or "disabled_by" not in changes:
            return
        if self._refresh_adaptation_sensors_enabled():
            self._update_timer()

    def _on_controller_config_updated(self, _event: ControllerConfigUpdated) -> None:
        new_options = dict(self.entry.options)
        if new_options == self._last_options_snapshot:
            return
        self._last_options_snapshot = new_options
        self._invalidate_runtime_options_cache()
        self._invalidate_configured_schedule_times_cache()
        self._invalidate_room_clamp_cache()
        self._invalidate_shared_adaptive_values_cache()
        self.hass.async_create_task(self._async_refresh_solar_events())
        new_interval = int(new_options.get(CONF_INTERVAL, DEFAULT_INTERVAL))
        if self._interval_unsubscriber is not None and new_interval != self._current_interval_seconds:
            self._stop_timer()
            self._start_timer()
        on_entity_ids = [eid for eid in self.managed_entity_ids if (light := self._lights.get(eid)) and light.is_on]
        if on_entity_ids:
            self.hass.async_create_task(self.async_refresh(on_entity_ids, transition_override=0))
        self._arm_schedule_timers()
        self.hass.async_create_task(self._async_try_resume())

    def _on_controller_enabled_changed(self, _event: ControllerEnabledChanged) -> None:
        """Schedule immediate refresh for currently-on lights when enable toggles.

        The enable/disable filtering happens inside async_refresh,
        so a disable toggle becomes a no-op (all lights filtered out) while an
        enable toggle adapts immediately with a zero transition override.
        """
        if not is_controller_enabled(self.hass, self.entry_id):
            self.clear_preview()
        on_entity_ids = [eid for eid in self.managed_entity_ids if (light := self._lights.get(eid)) and light.is_on]
        if on_entity_ids:
            self.hass.async_create_task(self.async_refresh(on_entity_ids, transition_override=0))
        self._update_timer()

    @callback
    def _on_registry_updated(self, _event: Event[Mapping[str, object]]) -> None:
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

    def _auto_sleep_active(self) -> bool:
        return self._schedule_override.auto_sleep_mode or bool(
            self.entry.options.get(CONF_AUTO_SLEEP_MODE, DEFAULT_AUTO_SLEEP_MODE)
        )

    def _current_brightness_overrides(self, now: datetime) -> BrightnessRampOverrides | None:
        return self._brightness_overrides(now, self._solar_geometry.user_window)

    def _brightness_overrides(self, now: datetime, window: DaylightWindow | None) -> BrightnessRampOverrides | None:
        if window is None:
            return None
        tzinfo = self._get_tzinfo()
        if tzinfo is None:
            return None
        now_local = now.astimezone(tzinfo)
        config_wake, config_sleep = self._get_configured_schedule_times()

        wake_time = self._schedule_override.wake_time or config_wake
        sleep_time = self._schedule_override.sleep_time or config_sleep

        return apply_brightness_ramp_overrides(
            window,
            wake_time,
            sleep_time,
            now_local,
            tzinfo,
        )

    def _get_configured_schedule_times(self) -> tuple[time | None, time | None]:
        if self._configured_schedule_times is None:
            self._configured_schedule_times = (
                self._parse_config_time(CONF_WAKE_TIME),
                self._parse_config_time(CONF_SLEEP_TIME),
            )
        return self._configured_schedule_times

    def _parse_config_time(self, config_key: str) -> time | None:
        raw = self.entry.options.get(config_key)
        if raw is None:
            return None
        if isinstance(raw, time):
            return raw
        if isinstance(raw, str):
            try:
                return time.fromisoformat(raw)
            except ValueError:
                return None
        return None

    def _on_schedule_override_changed(self, _event: ScheduleOverrideChanged) -> None:
        self._invalidate_shared_adaptive_values_cache()
        self.hass.async_create_task(self._async_refresh_solar_events())
        on_entity_ids = [eid for eid in self.managed_entity_ids if (light := self._lights.get(eid)) and light.is_on]
        if on_entity_ids:
            self.hass.async_create_task(self.async_refresh(on_entity_ids, transition_override=0))

    def _on_external_turn_on_detected(self, event: ExternalTurnOnDetected) -> None:
        light = self._lights.get(event.entity_id)
        if light is None:
            return
        enabled = self.is_enabled(event.entity_id)
        decision = classify_external_turn_on(event.attributes, light.last_applied_attrs)
        is_manual = decision.brightness_manual or decision.color_manual
        if is_manual:
            changed = light.mark_manual(brightness=decision.brightness_manual, color=decision.color_manual)
            transition = ManualTransition.ACTIVATED if changed else ManualTransition.REFRESH
            self.dispatcher.dispatch(ManualStateChanged(entity_id=event.entity_id, transition=transition))
        if enabled:
            if is_manual:
                _LOGGER.debug(
                    "external turn-on: %s classified as manual (brightness=%s color=%s context=%s)",
                    event.entity_id,
                    decision.brightness_manual,
                    decision.color_manual,
                    event.context_id,
                )
            else:
                _LOGGER.debug(
                    "external turn-on: %s classified as non-manual — applying adaptive values (context=%s)",
                    event.entity_id,
                    event.context_id,
                )
            self.hass.async_create_task(self.async_refresh([event.entity_id], transition_override=0))

    @callback
    def _on_manual_state_changed_for_cancel(self, event: ManualStateChanged) -> None:
        if event.transition is not ManualTransition.ACTIVATED:
            return
        light = self._lights.get(event.entity_id)
        if light is None:
            return
        light.cancel_inflight()

    def _on_controller_tick(self, event: ControllerTick) -> None:
        preview = self._preview
        frame = event.preview_frame
        if frame is not None and (preview is None or preview.frame is not frame):
            return
        runtime = self._snapshot_runtime_options()
        entity_ids = preview.targets if frame is not None and preview is not None else self._lights
        for entity_id in entity_ids:
            light = self._lights[entity_id]
            if frame is None and preview is not None and entity_id in preview.targets:
                continue
            if not light.is_on or not self.is_enabled(entity_id):
                continue
            self.hass.async_create_task(self._async_apply_tick(entity_id, light, event, runtime))

    async def _async_apply_tick(
        self, entity_id: str, light: ManagedLight, tick: ControllerTick, runtime: RuntimeOptions
    ) -> None:
        if not self.is_enabled(entity_id) or self._preview_frame_for(entity_id) is not tick.preview_frame:
            return
        # A playback frame can replace the last fade; normal ticks wait for it.
        if tick.preview_frame is None and light.is_transitioning(tick.now):
            _LOGGER.debug("tick: skipping %s — still transitioning from previous turn-on", entity_id)
            return
        await self._async_apply_light(
            entity_id,
            light,
            shared=tick.adaptive_values,
            runtime=runtime,
            transition=tick.transition,
            now=tick.now,
            preview_frame=tick.preview_frame,
            sleep_mode=tick.sleep_mode_override,
        )

    async def async_compute_adaptive_patch(self, entity_id: str) -> dict[str, object] | None:
        """Compute the current adaptive light.turn_on patch for one managed light."""
        light = self._lights.get(entity_id)
        if light is None:
            return None

        if not self.is_enabled(entity_id):
            return None

        if light.capabilities is None:
            await light.async_fetch_capabilities(self.hass)

        shared_values, sleep_mode = await self._async_current_sample(entity_id)
        if shared_values is None or self._lights.get(entity_id) is not light or not self.is_enabled(entity_id):
            return None
        runtime = self._snapshot_runtime_options()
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
        adapt_mode = (
            light.overrides.adapt_mode if light.overrides.adapt_mode is not None else runtime.adapt_mode_default
        )
        return light.build_turn_on_patch(
            adapt_mode=adapt_mode,
            adaptive_values=adaptive_values,
            sleep_brightness_pct=runtime.sleep_brightness_pct,
            sleep_color_temp=runtime.sleep_color_temp,
            kelvin_to_rgb=_kelvin_to_rgb,
            kelvin_clamp=kelvin_clamp,
            sleep_mode=sleep_mode,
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
    def _async_handle_interval(self, wall_now: datetime) -> None:
        self._queue_tick(wall_now)

    @callback
    def _queue_tick(
        self,
        wall_now: datetime,
        frame: _PreviewFrame | None = None,
        *,
        transition_override: float | None = None,
    ) -> None:
        """Publish one sample to the lights using live time or this preview frame."""
        now = self.adaptation_clock() if frame is None else frame.at

        async def _fire() -> None:
            runtime = self._snapshot_runtime_options()
            if frame is None:
                shared_values = await self._async_get_shared_adaptive_values(now, runtime)
                sleep_mode = None
            else:
                shared_values, sleep_mode = await self._async_sample(frame)
            if shared_values is None:
                return
            if frame is None:
                self.dispatcher.dispatch(
                    AdaptiveValuesUpdated(entity_id=self.entry.entry_id, adaptive_values=shared_values)
                )
            self.dispatcher.dispatch(
                ControllerTick(
                    now=wall_now,
                    adaptation_time=now,
                    adaptive_values=shared_values,
                    transition=runtime.transition if transition_override is None else transition_override,
                    preview_frame=frame,
                    sleep_mode_override=sleep_mode,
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
        attributes = dict(new_state.attributes) if new_state is not None else {}

        was_available = light.is_available
        result = light.handle_state_changed(new_state_str, old_state_str, attributes)
        if was_available != light.is_available:
            if light.is_available:
                _LOGGER.info("%s is available again", entity_id)
            else:
                _LOGGER.info("%s became unavailable", entity_id)
        if result.capabilities_changed:
            self._invalidate_room_clamp_cache()

        if light.is_on:
            self._active_lights.add(entity_id)
        else:
            self._active_lights.discard(entity_id)

        if new_state_str == "off" or not light.is_available:
            light.cancel_inflight()

        self._update_timer()

        self.dispatcher.dispatch(LightStateChanged(entity_id=entity_id))

        context_id = event.context.id if event.context else ""
        if (
            old_state_str == "off"
            and new_state_str == "on"
            and not is_alx_context(self.hass, context_id)
            and not consume_intercepted_turn_on(self.hass, context_id, entity_id)
        ):
            self.dispatcher.dispatch(
                ExternalTurnOnDetected(
                    entity_id=entity_id,
                    attributes=attributes,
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
    ) -> ManualTransition | None:
        """
        Apply a (pre-parsed, pre-expanded) manual light.turn_on call to one owned light.

        Called by the shared service-call dispatcher (interceptor.py) for each leaf
        entity_id this controller owns. Returns None if the entity is not managed,
        ManualTransition.ACTIVATED if flags changed, or ManualTransition.REFRESH if
        already flagged (idempotent).
        """
        light = self._lights.get(entity_id)
        if light is None:
            return None
        light_was_on = light.is_on
        info = ServiceCallInfo(
            context_id=context_id,
            entity_id=entity_id,
            has_brightness=has_brightness,
            has_color=has_color,
            light_was_on=light_was_on,
        )
        activated = light.handle_manual_service_call(info, self.get_adapt_mode(entity_id))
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
        return ManualTransition.ACTIVATED if activated else ManualTransition.REFRESH

    @property
    def controller_name(self) -> str:
        return self.entry.title or self.entry_id


def _resolve_clearable(value: object, current: time | None) -> time | None:
    if value is _UNSET:
        return current
    return value if isinstance(value, time) else None


def _coerce_brightness_mode(value: object) -> Literal["circadian"]:
    _ = value  # currently only one mode; kept for future expansion
    return "circadian"


def _coerce_color_mode(value: object) -> Literal["circadian"]:
    _ = value  # currently only one mode; kept for future expansion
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
