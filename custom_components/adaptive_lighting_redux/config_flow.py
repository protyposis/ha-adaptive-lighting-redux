"""Config flow for Adaptive Lighting Redux.

Two-level architecture:
  Level 1: Controller config entry — light cycle settings, manual control mode.
  Level 2: Per-light subentry (ConfigSubentry) — target light + per-light overrides.

A light entity can only belong to ONE controller (enforced by checking all existing subentries).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import timedelta
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.components.light.const import DOMAIN as LIGHT_DOMAIN
from homeassistant.config_entries import (
    SOURCE_IMPORT,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryData,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import SectionConfig, section
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import ensure_unique_string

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
    CONF_OVERRIDE_TURN_ON_TRANSITION_OVERRIDE,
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
    SUBENTRY_TYPE_CONTROLLER,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    WorkaroundType,
)
from .discovery import async_get_discoverable_light, async_get_discovery_controllers
from .group_expansion import expand_light_groups, is_light_group
from .sun_events import EVENING_EVENTS_CHRONOLOGICAL, MORNING_EVENTS_CHRONOLOGICAL

if TYPE_CHECKING:
    from . import AdaptiveLightingConfigEntry

_LOGGER = logging.getLogger(__name__)

# The leading space is intentional. Home Assistant sorts subentries alphabetically
# by title (Intl.Collator). A space sorts before all letters, keeping the
# controller first in the integration-page list regardless of light names.
CONTROLLER_SUBENTRY_TITLE = " Controller"


def _controller_schema(defaults: Mapping[str, object] | None = None) -> probatio.Schema:
    d = defaults or {}

    general_fields: dict[object, object] = {
        probatio.Required(CONF_CONTROLLER_NAME, default=d.get(CONF_CONTROLLER_NAME, "ALX")): selector.TextSelector(),
        probatio.Required(
            CONF_ADAPT_MODE, default=d.get(CONF_ADAPT_MODE, AdaptMode.ADAPT_PARTIAL)
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[e.value for e in AdaptMode],
                translation_key="adapt_mode",
            )
        ),
        probatio.Required(
            CONF_ROOM_COLOR_NORMALIZATION,
            default=d.get(CONF_ROOM_COLOR_NORMALIZATION, DEFAULT_ROOM_COLOR_NORMALIZATION),
        ): selector.BooleanSelector(),
    }

    brightness_adaptation_fields: dict[object, object] = {
        probatio.Required(
            CONF_MIN_BRIGHTNESS, default=d.get(CONF_MIN_BRIGHTNESS, DEFAULT_MIN_BRIGHTNESS)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.SLIDER
            )
        ),
        probatio.Required(
            CONF_MAX_BRIGHTNESS, default=d.get(CONF_MAX_BRIGHTNESS, DEFAULT_MAX_BRIGHTNESS)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.SLIDER
            )
        ),
    }

    color_adaptation_fields: dict[object, object] = {
        probatio.Required(
            CONF_MIN_COLOR_TEMP, default=d.get(CONF_MIN_COLOR_TEMP, DEFAULT_MIN_COLOR_TEMP)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1000, max=10000, step=50, unit_of_measurement="K", mode=selector.NumberSelectorMode.BOX
            )
        ),
        probatio.Required(
            CONF_MAX_COLOR_TEMP, default=d.get(CONF_MAX_COLOR_TEMP, DEFAULT_MAX_COLOR_TEMP)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1000, max=10000, step=50, unit_of_measurement="K", mode=selector.NumberSelectorMode.BOX
            )
        ),
    }

    daily_cycle_sun_fields: dict[object, object] = {
        probatio.Optional(
            CONF_SUNRISE_EVENT,
            default=str(d.get(CONF_SUNRISE_EVENT, DEFAULT_SUNRISE_EVENT)),
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[e.value for e in MORNING_EVENTS_CHRONOLOGICAL],
                translation_key="sunrise_event",
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        ),
        probatio.Optional(
            CONF_SUNSET_EVENT,
            default=str(d.get(CONF_SUNSET_EVENT, DEFAULT_SUNSET_EVENT)),
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[e.value for e in EVENING_EVENTS_CHRONOLOGICAL],
                translation_key="sunset_event",
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        ),
        probatio.Optional(
            CONF_SUNRISE_OFFSET_MINUTES,
            default=d.get(CONF_SUNRISE_OFFSET_MINUTES, DEFAULT_OFFSET_MINUTES),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=OFFSET_MIN_MINUTES,
                max=OFFSET_MAX_MINUTES,
                step=1,
                unit_of_measurement="min",
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
        probatio.Optional(
            CONF_SUNSET_OFFSET_MINUTES,
            default=d.get(CONF_SUNSET_OFFSET_MINUTES, DEFAULT_OFFSET_MINUTES),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=OFFSET_MIN_MINUTES,
                max=OFFSET_MAX_MINUTES,
                step=1,
                unit_of_measurement="min",
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
    }

    sleep_fields: dict[object, object] = {
        probatio.Required(
            CONF_SLEEP_COLOR_TEMP, default=d.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=500, max=5000, step=50, unit_of_measurement="K", mode=selector.NumberSelectorMode.BOX
            )
        ),
        probatio.Required(
            CONF_SLEEP_BRIGHTNESS, default=d.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.SLIDER
            )
        ),
        probatio.Required(
            CONF_SLEEP_TRANSITION, default=d.get(CONF_SLEEP_TRANSITION, DEFAULT_SLEEP_TRANSITION)
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=300, step=1, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX
            )
        ),
        probatio.Required(
            CONF_AUTO_SLEEP_MODE, default=d.get(CONF_AUTO_SLEEP_MODE, DEFAULT_AUTO_SLEEP_MODE)
        ): selector.BooleanSelector(),
    }

    _wake_time_val = d.get(CONF_WAKE_TIME)
    _sleep_time_val = d.get(CONF_SLEEP_TIME)
    daily_cycle_fields: dict[object, object] = {
        probatio.Optional(
            CONF_WAKE_TIME, default=probatio.UNDEFINED if _wake_time_val is None else _wake_time_val
        ): selector.TimeSelector(selector.TimeSelectorConfig()),
        probatio.Optional(
            CONF_SLEEP_TIME, default=probatio.UNDEFINED if _sleep_time_val is None else _sleep_time_val
        ): selector.TimeSelector(selector.TimeSelectorConfig()),
    }

    daylight_control_fields: dict[object, object] = {
        probatio.Required(
            CONF_DAYLIGHT_MIN,
            default=_duration_selector_default(d.get(CONF_DAYLIGHT_MIN), DEFAULT_DAYLIGHT_MIN),
        ): selector.DurationSelector(selector.DurationSelectorConfig(enable_day=False, enable_second=False)),
        probatio.Required(
            CONF_DAYLIGHT_MAX,
            default=_duration_selector_default(d.get(CONF_DAYLIGHT_MAX), DEFAULT_DAYLIGHT_MAX),
        ): selector.DurationSelector(selector.DurationSelectorConfig(enable_day=False, enable_second=False)),
        probatio.Required(
            CONF_MORNING_RAMP_MIN,
            default=_duration_selector_default(d.get(CONF_MORNING_RAMP_MIN), DEFAULT_MORNING_RAMP_MIN),
        ): selector.DurationSelector(selector.DurationSelectorConfig(enable_day=False, enable_second=False)),
        probatio.Required(
            CONF_MORNING_RAMP_MAX,
            default=_duration_selector_default(d.get(CONF_MORNING_RAMP_MAX), DEFAULT_MORNING_RAMP_MAX),
        ): selector.DurationSelector(selector.DurationSelectorConfig(enable_day=False, enable_second=False)),
        probatio.Required(
            CONF_EVENING_RAMP_MIN,
            default=_duration_selector_default(d.get(CONF_EVENING_RAMP_MIN), DEFAULT_EVENING_RAMP_MIN),
        ): selector.DurationSelector(selector.DurationSelectorConfig(enable_day=False, enable_second=False)),
        probatio.Required(
            CONF_EVENING_RAMP_MAX,
            default=_duration_selector_default(d.get(CONF_EVENING_RAMP_MAX), DEFAULT_EVENING_RAMP_MAX),
        ): selector.DurationSelector(selector.DurationSelectorConfig(enable_day=False, enable_second=False)),
    }

    timing_fields: dict[object, object] = {
        probatio.Required(CONF_INTERVAL, default=d.get(CONF_INTERVAL, DEFAULT_INTERVAL)): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=10, max=3600, step=10, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX
            )
        ),
        probatio.Required(CONF_TRANSITION, default=d.get(CONF_TRANSITION, DEFAULT_TRANSITION)): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=300, step=1, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX
            )
        ),
    }

    _turn_on_transition_val = d.get(CONF_TURN_ON_TRANSITION)
    turn_on_behavior_fields: dict[object, object] = {
        probatio.Optional(
            CONF_TURN_ON_TRANSITION,
            default=probatio.UNDEFINED if _turn_on_transition_val is None else _turn_on_transition_val,
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=100, step=0.1, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX
            )
        ),
    }

    return probatio.Schema(
        {
            probatio.Required("general"): section(probatio.Schema(general_fields), SectionConfig(collapsed=False)),
            probatio.Required("daily_cycle"): section(
                probatio.Schema({**daily_cycle_fields, **daily_cycle_sun_fields, **daylight_control_fields}),
                SectionConfig(collapsed=True),
            ),
            probatio.Required("brightness_adaptation"): section(
                probatio.Schema(brightness_adaptation_fields), SectionConfig(collapsed=True)
            ),
            probatio.Required("color_adaptation"): section(
                probatio.Schema(color_adaptation_fields), SectionConfig(collapsed=True)
            ),
            probatio.Required("sleep"): section(probatio.Schema(sleep_fields), SectionConfig(collapsed=True)),
            probatio.Optional("turn_on_behavior"): section(
                probatio.Schema(turn_on_behavior_fields), SectionConfig(collapsed=True)
            ),
            probatio.Required("timing"): section(probatio.Schema(timing_fields), SectionConfig(collapsed=True)),
        }
    )


def _light_subentry_schema(
    hass: HomeAssistant,
    defaults: Mapping[str, object] | None = None,
    exclude_entity_ids: list[str] | None = None,
    *,
    multiple: bool = False,
) -> probatio.Schema:
    """Schema for per-light subentry configuration."""
    d = defaults or {}
    light_default = d.get(CONF_LIGHT_ENTITY_ID, [] if multiple else probatio.UNDEFINED)
    light_fields: dict[object, object] = {
        probatio.Required(CONF_LIGHT_ENTITY_ID, default=light_default): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=LIGHT_DOMAIN, multiple=multiple)
        ),
    }
    control_mode_fields: dict[object, object] = {
        probatio.Optional(
            CONF_WORKAROUND, default=d.get(CONF_WORKAROUND, WorkaroundType.AUTO)
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[e.value for e in WorkaroundType],
                translation_key="workaround",
            )
        ),
    }
    manual_adjust_fields: dict[object, object] = {
        probatio.Optional(
            CONF_OVERRIDE_ADAPT_MODE,
            default=d.get(CONF_OVERRIDE_ADAPT_MODE, "controller"),
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=["controller"] + [e.value for e in AdaptMode],
                translation_key="adapt_mode_optional",
            )
        ),
    }
    brightness_adaptation_fields: dict[object, object] = {
        probatio.Optional(
            CONF_OVERRIDE_MIN_BRIGHTNESS,
            default=d.get(CONF_OVERRIDE_MIN_BRIGHTNESS, probatio.UNDEFINED),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.SLIDER
            )
        ),
        probatio.Optional(
            CONF_OVERRIDE_MAX_BRIGHTNESS,
            default=d.get(CONF_OVERRIDE_MAX_BRIGHTNESS, probatio.UNDEFINED),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1, max=100, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.SLIDER
            )
        ),
    }
    color_adaptation_fields: dict[object, object] = {
        probatio.Optional(
            CONF_OVERRIDE_MIN_COLOR_TEMP,
            default=d.get(CONF_OVERRIDE_MIN_COLOR_TEMP, probatio.UNDEFINED),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1000, max=10000, step=50, unit_of_measurement="K", mode=selector.NumberSelectorMode.BOX
            )
        ),
        probatio.Optional(
            CONF_OVERRIDE_MAX_COLOR_TEMP,
            default=d.get(CONF_OVERRIDE_MAX_COLOR_TEMP, probatio.UNDEFINED),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1000, max=10000, step=50, unit_of_measurement="K", mode=selector.NumberSelectorMode.BOX
            )
        ),
    }
    turn_on_behavior_fields: dict[object, object] = {
        probatio.Optional(
            CONF_OVERRIDE_TURN_ON_TRANSITION_OVERRIDE,
            default=d.get(CONF_OVERRIDE_TURN_ON_TRANSITION_OVERRIDE, False),
        ): selector.BooleanSelector(),
        probatio.Optional(
            CONF_OVERRIDE_TURN_ON_TRANSITION,
            default=d.get(CONF_OVERRIDE_TURN_ON_TRANSITION, probatio.UNDEFINED),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=100, step=0.1, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX
            )
        ),
    }
    return probatio.Schema(
        {
            probatio.Required("light"): section(probatio.Schema(light_fields), SectionConfig(collapsed=False)),
            probatio.Required("control_mode"): section(
                probatio.Schema(control_mode_fields), SectionConfig(collapsed=True)
            ),
            probatio.Required("manual_adjust"): section(
                probatio.Schema(manual_adjust_fields), SectionConfig(collapsed=True)
            ),
            probatio.Optional("brightness_adaptation"): section(
                probatio.Schema(brightness_adaptation_fields), SectionConfig(collapsed=True)
            ),
            probatio.Optional("color_adaptation"): section(
                probatio.Schema(color_adaptation_fields), SectionConfig(collapsed=True)
            ),
            probatio.Optional("turn_on_behavior"): section(
                probatio.Schema(turn_on_behavior_fields), SectionConfig(collapsed=True)
            ),
        }
    )


def _friendly_title(hass: HomeAssistant, entity_id: str) -> str:
    entity_registry = er.async_get(hass)
    area_registry = ar.async_get(hass)

    entry = entity_registry.async_get(entity_id)
    state = hass.states.get(entity_id)
    state_name = state.name if state is not None else None

    if entry is None:
        return state_name or entity_id

    name: str = entry.name or entry.original_name or state_name or entity_id

    area_id = entry.area_id
    if area_id is None and entry.device_id is not None:
        device = dr.async_get(hass).async_get(entry.device_id)
        area_id = device.area_id if device else None

    area_entry = area_registry.async_get_area(area_id) if area_id else None
    if area_entry is not None:
        return f"{name} · {area_entry.name}"
    return name


@callback
def _async_add_light_subentry(hass: HomeAssistant, entry: ConfigEntry, title: str, data: Mapping[str, object]) -> None:
    hass.config_entries.async_add_subentry(
        entry,
        ConfigSubentry(
            subentry_type=SUBENTRY_TYPE_LIGHT,
            title=title,
            data=MappingProxyType(data),
            unique_id=None,
        ),
    )


def _get_all_attached_light_ids(hass: HomeAssistant, exclude_subentry_id: str | None = None) -> set[str]:
    """Return all light entity IDs already attached to any AL controller."""
    attached: set[str] = set()
    for entry in hass.config_entries.async_entries(DOMAIN):
        for subentry in entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_TYPE_LIGHT and subentry.subentry_id != exclude_subentry_id:
                light_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
                if light_id:
                    attached.add(light_id)
    return attached


def _get_attached_light_owners(hass: HomeAssistant) -> dict[str, str]:
    owners: dict[str, str] = {}
    for entry in hass.config_entries.async_entries(DOMAIN):
        for subentry in entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_TYPE_LIGHT:
                light_id = subentry.data.get(CONF_LIGHT_ENTITY_ID)
                if light_id:
                    owners[light_id] = entry.title
    return owners


def _is_group_entity(hass: HomeAssistant, entity_id: str) -> bool:
    return is_light_group(hass, entity_id)


def _controller_name_in_use(hass: HomeAssistant, name: str, *, exclude: ConfigEntry | None = None) -> bool:
    return any(
        entry is not exclude and entry.title == name and entry.data.get("entry_type") != ENTRY_TYPE_SIMULATED
        for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False)
    )


class AdaptiveLightingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config flow for creating a new Adaptive Lighting controller."""

    VERSION = 1
    MINOR_VERSION = 3

    async def _async_set_new_controller_id(self, name: str) -> None:
        unique_id = f"al_controller_{name}"
        # A renamed controller keeps its ID, so the former name may need a new ID.
        used_ids = self._async_current_ids()
        if unique_id in used_ids:
            unique_id = ensure_unique_string(f"al_controller_id:{name}", (uid for uid in used_ids if uid is not None))
        await self.async_set_unique_id(unique_id)

    async def async_step_integration_discovery(self, discovery_info: dict[str, object]) -> ConfigFlowResult:
        light_id = discovery_info.get("entity_registry_id")
        if not isinstance(light_id, str):
            return self.async_abort(reason="discovered_light_unavailable")
        self._discovered_light_id = light_id
        await self.async_set_unique_id(f"al_light_{light_id}")
        self._abort_if_unique_id_configured()
        return await self.async_step_add_discovered_light()

    async def async_step_add_discovered_light(self, user_input: dict[str, str] | None = None) -> ConfigFlowResult:
        light = async_get_discoverable_light(self.hass, self._discovered_light_id)
        if light is None:
            return self.async_abort(reason="discovered_light_unavailable")
        if light.entity_id in _get_all_attached_light_ids(self.hass):
            return self.async_abort(reason="discovered_light_already_attached")

        controllers = async_get_discovery_controllers(self.hass)
        if not controllers:
            return self.async_abort(reason="no_discovery_controllers")

        title = _friendly_title(self.hass, light.entity_id)
        errors: dict[str, str] = {}
        if user_input is not None:
            if (controller := controllers.get(user_input["controller"])) is not None:
                _async_add_light_subentry(self.hass, controller, title, {CONF_LIGHT_ENTITY_ID: light.entity_id})
                return self.async_abort(
                    reason="discovered_light_added",
                    description_placeholders={"name": title, "controller": controller.title},
                )
            errors["controller"] = "discovery_controller_unavailable"

        self.context["title_placeholders"] = {"name": title}
        options = [selector.SelectOptionDict(value=entry.entry_id, label=entry.title) for entry in controllers.values()]
        return self.async_show_form(
            step_id="add_discovered_light",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        "controller", default=options[0]["value"] if len(options) == 1 else probatio.UNDEFINED
                    ): selector.SelectSelector(selector.SelectSelectorConfig(options=options)),
                }
            ),
            errors=errors,
            description_placeholders={"name": title},
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _flatten_sections(user_input)
            name = flat.get(CONF_CONTROLLER_NAME, "").strip()
            if not name:
                errors[CONF_CONTROLLER_NAME] = "name_required"
            _validate_daylight_control(flat, errors)
            if not errors:
                if _controller_name_in_use(self.hass, name):
                    return self.async_abort(reason="already_configured")
                await self._async_set_new_controller_id(name)
                return self.async_create_entry(
                    title=name,
                    data={CONF_CONTROLLER_NAME: name},
                    options=_options_from_input(flat),
                    subentries=[
                        ConfigSubentryData(
                            data={},
                            subentry_type=SUBENTRY_TYPE_CONTROLLER,
                            title=CONTROLLER_SUBENTRY_TITLE,
                            unique_id=None,
                        )
                    ],
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_controller_schema(user_input),
            errors=errors,
        )

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        if import_data.get("entry_type") == ENTRY_TYPE_SIMULATED:
            await self.async_set_unique_id(ENTRY_TYPE_SIMULATED)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title="Simulated Lights", data=import_data)
        name = import_data[CONF_CONTROLLER_NAME]
        data = {CONF_CONTROLLER_NAME: name, CONF_LIGHTS: import_data.get(CONF_LIGHTS, [])}
        options = {
            k: v for k, v in import_data.items() if k not in {CONF_CONTROLLER_NAME, CONF_LIGHTS} and v is not None
        }
        entry = next(
            (
                entry
                for entry in self._async_current_entries(include_ignore=False)
                if entry.source == SOURCE_IMPORT
                and entry.data.get(CONF_CONTROLLER_NAME) == name
                and entry.data.get("entry_type") != ENTRY_TYPE_SIMULATED
            ),
            None,
        )
        if entry is not None:
            await self.async_set_unique_id(entry.unique_id)
            if entry.data != data or entry.options != options:
                # Unload before updating so the old controller's update listener cannot start work during reload.
                reload = entry.state in (ConfigEntryState.LOADED, ConfigEntryState.SETUP_RETRY) and (
                    await self.hass.config_entries.async_unload(entry.entry_id)
                )
                self.hass.config_entries.async_update_entry(entry, data=data, options=options)
                if reload:
                    self.hass.config_entries.async_schedule_reload(entry.entry_id)
            return self.async_abort(reason="already_configured")
        if _controller_name_in_use(self.hass, name):
            return self.async_abort(reason="already_configured")
        await self._async_set_new_controller_id(name)
        return self.async_create_entry(
            title=name,
            data=data,
            options=options,
            subentries=[
                ConfigSubentryData(
                    data={},
                    subentry_type=SUBENTRY_TYPE_CONTROLLER,
                    title=CONTROLLER_SUBENTRY_TITLE,
                    unique_id=None,
                )
            ],
        )

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry: AdaptiveLightingConfigEntry) -> bool:
        return config_entry.data.get("entry_type") != ENTRY_TYPE_SIMULATED

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()

        if user_input is not None:
            flat = _flatten_sections(user_input)
            name = flat.get(CONF_CONTROLLER_NAME, "").strip()
            if not name:
                errors[CONF_CONTROLLER_NAME] = "name_required"
            elif name != entry.title and _controller_name_in_use(self.hass, name, exclude=entry):
                errors[CONF_CONTROLLER_NAME] = "name_in_use"
            _validate_daylight_control(flat, errors)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    title=name,
                    options=_options_from_input(flat),
                )

        current = dict(entry.options)
        current.setdefault(CONF_CONTROLLER_NAME, entry.title)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_controller_schema(current),
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(config_entry: AdaptiveLightingConfigEntry) -> AdaptiveLightingOptionsFlow:
        return AdaptiveLightingOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: AdaptiveLightingConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        if config_entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
            return {}
        return {SUBENTRY_TYPE_LIGHT: LightSubentryFlow}


class AdaptiveLightingOptionsFlow(OptionsFlow):
    """Options flow for editing an existing Adaptive Lighting controller."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _flatten_sections(user_input)
            name = flat.get(CONF_CONTROLLER_NAME, "").strip()
            if not name:
                errors[CONF_CONTROLLER_NAME] = "name_required"
            elif name != self.config_entry.title and _controller_name_in_use(
                self.hass, name, exclude=self.config_entry
            ):
                errors[CONF_CONTROLLER_NAME] = "name_in_use"
            _validate_daylight_control(flat, errors)
            if not errors:
                if name != self.config_entry.title:
                    self.hass.config_entries.async_update_entry(self.config_entry, title=name)
                return self.async_create_entry(data=_options_from_input(flat))

        current = dict(self.config_entry.options)
        current.setdefault(CONF_CONTROLLER_NAME, self.config_entry.title)
        return self.async_show_form(
            step_id="init",
            data_schema=_controller_schema(current),
            errors=errors,
        )


class LightSubentryFlow(ConfigSubentryFlow):
    """Subentry flow for attaching a light to an AL controller."""

    _split_source_label: str | None = None
    _split_members_to_add: list[str] = []
    _split_members_skipped: list[str] = []
    _split_user_input: dict[str, Any] = {}
    _split_skipped_owners: dict[str, str] = {}

    async def _get_common_strings(self) -> dict[str, str]:
        """Load reusable translation strings via the standard HA translation API."""
        translations = await async_get_translations(self.hass, self.hass.config.language or "en", "common", [DOMAIN])
        prefix = f"component.{DOMAIN}.common."
        return {key.removeprefix(prefix): value for key, value in translations.items() if key.startswith(prefix)}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _flatten_sections(user_input)
            raw = flat.get(CONF_LIGHT_ENTITY_ID, [])
            picked: list[str] = [raw] if isinstance(raw, str) else list(raw)
            if not picked:
                errors[CONF_LIGHT_ENTITY_ID] = "no_lights_selected"
            else:
                strings = await self._get_common_strings()
                expanded = expand_light_groups(self.hass, picked)
                owners = _get_attached_light_owners(self.hass)
                to_add = [m for m in expanded if m not in owners]
                skipped = [m for m in expanded if m in owners]
                skipped_owners = {m: owners[m] for m in skipped}
                selected_count = strings.get("selected_count", "")
                source_label = picked[0] if len(picked) == 1 else selected_count.format(count=len(picked))

                if not to_add:
                    another = strings.get("another_controller", "")
                    none_label = strings.get("none_label", "")
                    all_attached_item = strings.get("all_attached_item", "")
                    return self.async_abort(
                        reason="auto_split_all_attached_elsewhere",
                        description_placeholders={
                            "group": source_label,
                            "members_with_owners": "\n".join(
                                all_attached_item.format(member=m, controller=skipped_owners.get(m, another))
                                for m in skipped
                            )
                            or none_label,
                        },
                    )

                base_data = {k: v for k, v in flat.items() if k != CONF_LIGHT_ENTITY_ID}
                self._split_user_input = base_data
                self._split_members_to_add = to_add
                self._split_members_skipped = skipped
                self._split_skipped_owners = skipped_owners
                self._split_source_label = source_label

                if len(to_add) == 1 and not skipped and len(picked) == 1 and picked[0] == to_add[0]:
                    return self.async_create_entry(
                        title=_friendly_title(self.hass, to_add[0]),
                        data={**base_data, CONF_LIGHT_ENTITY_ID: to_add[0]},
                    )

                has_group = any(is_light_group(self.hass, eid) for eid in picked)
                if has_group:
                    return await self.async_step_confirm_split()
                return await self.async_step_confirm_split_no_group()

        return self.async_show_form(
            step_id="user",
            data_schema=_light_subentry_schema(self.hass, user_input, multiple=True),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Reconfigure (edit) an existing light subentry."""
        errors: dict[str, str] = {}

        if user_input is not None:
            flat = _flatten_sections(user_input)
            entity_id = flat.get(CONF_LIGHT_ENTITY_ID, "")
            attached = _get_all_attached_light_ids(self.hass, self._get_reconfigure_subentry().subentry_id)
            if _is_group_entity(self.hass, entity_id):
                errors[CONF_LIGHT_ENTITY_ID] = "light_is_group"
            elif entity_id in attached:
                errors[CONF_LIGHT_ENTITY_ID] = "light_already_attached"
            else:
                return self.async_update_and_abort(
                    self._get_entry(),
                    self._get_reconfigure_subentry(),
                    title=_friendly_title(self.hass, entity_id),
                    data=flat,
                )

        current = dict(self._get_reconfigure_subentry().data)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_light_subentry_schema(self.hass, current),
            errors=errors,
        )

    async def _async_show_confirm_menu(self, step_id: str) -> SubentryFlowResult:
        source_label = self._split_source_label
        members_to_add = self._split_members_to_add
        members_skipped = self._split_members_skipped
        skipped_owners = self._split_skipped_owners

        if source_label is None:
            return self.async_abort(reason="auto_split_no_new_members")

        strings = await self._get_common_strings()
        none_label = strings.get("none_label", "")
        another = strings.get("another_controller", "")
        skipped_item = strings.get("skipped_item", "")
        skipped_header = strings.get("skipped_section_header", "")

        placeholders = {
            "group": source_label,
            "total": str(len(members_to_add)),
            "members_to_add": "\n".join(f"- {m}" for m in members_to_add) or none_label,
            "skipped_section": (
                skipped_header
                + "\n".join(
                    skipped_item.format(member=m, controller=skipped_owners.get(m, another)) for m in members_skipped
                )
                if members_skipped
                else ""
            ),
        }

        return self.async_show_menu(
            step_id=step_id,
            menu_options=["confirm", "abort"],
            description_placeholders=placeholders,
        )

    async def async_step_confirm_split(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._async_show_confirm_menu("confirm_split")

    async def async_step_confirm_split_no_group(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._async_show_confirm_menu("confirm_split_no_group")

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        source_label = self._split_source_label
        attached = _get_all_attached_light_ids(self.hass)
        members_to_add = [member for member in self._split_members_to_add if member not in attached]

        if source_label is None or not members_to_add:
            return self.async_abort(reason="auto_split_no_new_members")

        entry = self._get_entry()
        for member in members_to_add:
            _async_add_light_subentry(
                self.hass,
                entry,
                _friendly_title(self.hass, member),
                {**self._split_user_input, CONF_LIGHT_ENTITY_ID: member},
            )
        return self.async_abort(
            reason="auto_split_complete",
            description_placeholders={
                "group": source_label,
                "count": str(len(members_to_add)),
            },
        )

    async def async_step_abort(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self.async_abort(reason="split_aborted")


_SECTION_KEYS = {
    "general",
    "daily_cycle",
    "brightness_adaptation",
    "color_adaptation",
    "sleep",
    "timing",
    "turn_on_behavior",
    "light",
    "control_mode",
    "manual_adjust",
}


def _flatten_sections(user_input: dict[str, Any]) -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in user_input.items():
        if key in _SECTION_KEYS and isinstance(value, dict):
            flat.update(value)
        else:
            flat[key] = value
    return flat


_DAYLIGHT_CONTROL_PAIRS: tuple[tuple[str, str], ...] = (
    (CONF_DAYLIGHT_MIN, CONF_DAYLIGHT_MAX),
    (CONF_MORNING_RAMP_MIN, CONF_MORNING_RAMP_MAX),
    (CONF_EVENING_RAMP_MIN, CONF_EVENING_RAMP_MAX),
)

_DAYLIGHT_CONTROL_MAX_SECONDS: dict[str, int] = {
    CONF_DAYLIGHT_MIN: 86400,
    CONF_DAYLIGHT_MAX: 86400,
    CONF_MORNING_RAMP_MIN: 43200,
    CONF_MORNING_RAMP_MAX: 43200,
    CONF_EVENING_RAMP_MIN: 43200,
    CONF_EVENING_RAMP_MAX: 43200,
}


def _duration_selector_default(value: object, fallback: timedelta) -> dict[str, int]:
    """Normalize a stored duration value to a DurationSelector-compatible dict.

    Handles three legacy/current shapes:
    - dict with hours/minutes/seconds keys (from DurationSelector) — returned as-is
      with values coerced to int.
    - int/float — treated as minutes (old storage format before DurationSelector).
    - timedelta — converted to hours/minutes/seconds.
    Falls back to ``fallback`` timedelta on any parse error.
    """
    if isinstance(value, dict):
        try:
            return {
                "hours": int(float(value.get("hours", 0) or 0)),
                "minutes": int(float(value.get("minutes", 0) or 0)),
                "seconds": int(float(value.get("seconds", 0) or 0)),
            }
        except TypeError, ValueError:
            pass
    elif isinstance(value, int | float):
        try:
            total_seconds = int(float(value) * 60)
            return {
                "hours": total_seconds // 3600,
                "minutes": (total_seconds % 3600) // 60,
                "seconds": total_seconds % 60,
            }
        except TypeError, ValueError:
            pass
    elif isinstance(value, timedelta):
        total_seconds = int(value.total_seconds())
        return {
            "hours": total_seconds // 3600,
            "minutes": (total_seconds % 3600) // 60,
            "seconds": total_seconds % 60,
        }
    total_seconds = int(fallback.total_seconds())
    return {
        "hours": total_seconds // 3600,
        "minutes": (total_seconds % 3600) // 60,
        "seconds": total_seconds % 60,
    }


def _duration_dict_to_seconds(value: object) -> float | None:
    if isinstance(value, dict):
        try:
            return (
                float(value.get("hours", 0) or 0) * 3600
                + float(value.get("minutes", 0) or 0) * 60
                + float(value.get("seconds", 0) or 0)
            )
        except TypeError, ValueError:
            return None
    if isinstance(value, int | float):
        return float(value) * 60
    return None


def _validate_daylight_control(flat: dict[str, object], errors: dict[str, str]) -> None:
    for key, limit in _DAYLIGHT_CONTROL_MAX_SECONDS.items():
        secs = _duration_dict_to_seconds(flat.get(key))
        if secs is None:
            continue
        if secs < 0 or secs > limit:
            errors[key] = "daylight_duration_out_of_range"

    for min_key, max_key in _DAYLIGHT_CONTROL_PAIRS:
        if min_key in errors or max_key in errors:
            continue
        min_secs = _duration_dict_to_seconds(flat.get(min_key))
        max_secs = _duration_dict_to_seconds(flat.get(max_key))
        if min_secs is None or max_secs is None:
            continue
        if min_secs > max_secs:
            errors[min_key] = "daylight_min_exceeds_max"
            errors[max_key] = "daylight_min_exceeds_max"


def _options_from_input(user_input: dict[str, Any]) -> dict[str, Any]:
    skip = {CONF_CONTROLLER_NAME}
    return {k: v for k, v in user_input.items() if k not in skip and v is not None}
