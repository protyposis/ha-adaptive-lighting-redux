from __future__ import annotations

from datetime import timedelta
from types import MappingProxyType

import pytest
from homeassistant.config_entries import (
    SOURCE_IMPORT,
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntry,
    ConfigFlowResult,
    ConfigSubentry,
)
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adaptive_lighting_redux.config_flow import (
    CONTROLLER_SUBENTRY_TITLE,
    AdaptiveLightingConfigFlow,
    LightSubentryFlow,
    _duration_selector_default,
    _flatten_sections,
    _validate_daylight_control,
)
from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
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
    CONF_OVERRIDE_MAX_BRIGHTNESS,
    CONF_OVERRIDE_MIN_BRIGHTNESS,
    CONF_ROOM_COLOR_NORMALIZATION,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SLEEP_TRANSITION,
    CONF_SUNRISE_EVENT,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_EVENT,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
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
    SUBENTRY_TYPE_CONTROLLER,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
)

CONTROLLER_INPUT: dict[str, dict[str, object]] = {
    "general": {
        CONF_CONTROLLER_NAME: "Living Room",
        CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
        CONF_ROOM_COLOR_NORMALIZATION: DEFAULT_ROOM_COLOR_NORMALIZATION,
    },
    "daily_cycle": {
        CONF_SUNRISE_EVENT: str(DEFAULT_SUNRISE_EVENT),
        CONF_SUNSET_EVENT: str(DEFAULT_SUNSET_EVENT),
        CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
        CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
        CONF_DAYLIGHT_MIN: {"hours": 8, "minutes": 0, "seconds": 0},
        CONF_DAYLIGHT_MAX: {"hours": 16, "minutes": 0, "seconds": 0},
        CONF_MORNING_RAMP_MIN: {"hours": 0, "minutes": 20, "seconds": 0},
        CONF_MORNING_RAMP_MAX: {"hours": 1, "minutes": 30, "seconds": 0},
        CONF_EVENING_RAMP_MIN: {"hours": 1, "minutes": 0, "seconds": 0},
        CONF_EVENING_RAMP_MAX: {"hours": 4, "minutes": 0, "seconds": 0},
    },
    "brightness_adaptation": {
        CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
        CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
    },
    "color_adaptation": {
        CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
        CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
    },
    "sleep": {
        CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
        CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
        CONF_SLEEP_TRANSITION: DEFAULT_SLEEP_TRANSITION,
    },
    "timing": {
        CONF_TRANSITION: DEFAULT_TRANSITION,
        CONF_INTERVAL: DEFAULT_INTERVAL,
    },
}

_OPTIONS_SECTIONED: dict[str, dict[str, object]] = {
    "general": {
        CONF_CONTROLLER_NAME: "Living Room",
        CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
        CONF_ROOM_COLOR_NORMALIZATION: DEFAULT_ROOM_COLOR_NORMALIZATION,
    },
    "daily_cycle": {
        CONF_SUNRISE_EVENT: str(DEFAULT_SUNRISE_EVENT),
        CONF_SUNSET_EVENT: str(DEFAULT_SUNSET_EVENT),
        CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
        CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
        CONF_DAYLIGHT_MIN: {"hours": 8, "minutes": 0, "seconds": 0},
        CONF_DAYLIGHT_MAX: {"hours": 16, "minutes": 0, "seconds": 0},
        CONF_MORNING_RAMP_MIN: {"hours": 0, "minutes": 20, "seconds": 0},
        CONF_MORNING_RAMP_MAX: {"hours": 1, "minutes": 30, "seconds": 0},
        CONF_EVENING_RAMP_MIN: {"hours": 1, "minutes": 0, "seconds": 0},
        CONF_EVENING_RAMP_MAX: {"hours": 4, "minutes": 0, "seconds": 0},
    },
    "brightness_adaptation": {
        CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
        CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
    },
    "color_adaptation": {
        CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
        CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
    },
    "sleep": {
        CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
        CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
        CONF_SLEEP_TRANSITION: DEFAULT_SLEEP_TRANSITION,
    },
    "timing": {
        CONF_TRANSITION: DEFAULT_TRANSITION,
        CONF_INTERVAL: DEFAULT_INTERVAL,
    },
}


def _light_subentry_input(
    entity_id: str | list[str],
    *,
    override_min_brightness: int | None = None,
    override_max_brightness: int | None = None,
    multiple: bool = True,
) -> dict[str, dict[str, str | int | list[str]]]:
    if multiple:
        light_value: str | list[str] = [entity_id] if isinstance(entity_id, str) else list(entity_id)
    else:
        assert isinstance(entity_id, str)
        light_value = entity_id
    light: dict[str, str | int | list[str]] = {CONF_LIGHT_ENTITY_ID: light_value}
    brightness_adaptation: dict[str, str | int | list[str]] = {}
    if override_min_brightness is not None:
        brightness_adaptation[CONF_OVERRIDE_MIN_BRIGHTNESS] = override_min_brightness
    if override_max_brightness is not None:
        brightness_adaptation[CONF_OVERRIDE_MAX_BRIGHTNESS] = override_max_brightness
    return {
        "light": light,
        "control_mode": {},
        "manual_adjust": {},
        "brightness_adaptation": brightness_adaptation,
        "color_adaptation": {},
        "turn_on_behavior": {},
    }


async def test_config_flow_shows_form(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result.get("type") == FlowResultType.FORM
    assert result.get("step_id") == "user"
    assert result.get("errors") == {}


def _created_entry(result: ConfigFlowResult) -> ConfigEntry:
    assert result.get("type") is FlowResultType.CREATE_ENTRY
    entry = result.get("result")
    assert entry is not None
    return entry


async def test_config_flow_empty_name_returns_error(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={**CONTROLLER_INPUT, "general": {**CONTROLLER_INPUT["general"], CONF_CONTROLLER_NAME: ""}},
    )
    assert result.get("type") == FlowResultType.FORM
    errors = result.get("errors")
    assert errors is not None
    assert errors[CONF_CONTROLLER_NAME] == "name_required"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=CONTROLLER_INPUT)
    assert _created_entry(result).unique_id == "al_controller_Living Room"


async def test_config_flow_creates_entry(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input=CONTROLLER_INPUT,
    )
    assert result.get("type") == FlowResultType.CREATE_ENTRY
    assert result.get("title") == "Living Room"
    assert _created_entry(result).unique_id == "al_controller_Living Room"
    data = result.get("data")
    assert data is not None
    assert data[CONF_CONTROLLER_NAME] == "Living Room"


async def test_config_flow_duplicate_name_aborts(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    await hass.config_entries.flow.async_configure(result["flow_id"], user_input=CONTROLLER_INPUT)

    result2 = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result2 = await hass.config_entries.flow.async_configure(result2["flow_id"], user_input=CONTROLLER_INPUT)
    assert result2.get("type") == FlowResultType.ABORT
    assert result2.get("reason") == "already_configured"


@pytest.mark.parametrize("import_original_name", [False, True])
async def test_controller_name_can_be_reused_after_rename(hass: HomeAssistant, import_original_name: bool) -> None:
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    original = _created_entry(await hass.config_entries.flow.async_configure(flow["flow_id"], CONTROLLER_INPUT))
    options = await hass.config_entries.options.async_init(original.entry_id)
    rename = {**_OPTIONS_SECTIONED, "general": {**_OPTIONS_SECTIONED["general"], CONF_CONTROLLER_NAME: "Dining"}}
    await hass.config_entries.options.async_configure(options["flow_id"], rename)
    assert original.title == "Dining"
    assert original.unique_id == "al_controller_Living Room"

    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    blocked = await hass.config_entries.flow.async_configure(flow["flow_id"], rename)
    assert blocked.get("reason") == "already_configured"

    if import_original_name:
        config = {CONF_CONTROLLER_NAME: "Living Room", CONF_LIGHTS: [], CONF_INTERVAL: 45}
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data=config)
        replacement = _created_entry(result)
        repeat = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data=config)
        assert repeat.get("reason") == "already_configured"
    else:
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        replacement = _created_entry(await hass.config_entries.flow.async_configure(flow["flow_id"], CONTROLLER_INPUT))
    assert replacement.unique_id == "al_controller_id:Living Room"

    for manager, edit in (
        (hass.config_entries.options, await hass.config_entries.options.async_init(original.entry_id)),
        (
            hass.config_entries.flow,
            await hass.config_entries.flow.async_init(
                DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": original.entry_id}
            ),
        ),
    ):
        blocked = await manager.async_configure(edit["flow_id"], _OPTIONS_SECTIONED)
        assert blocked.get("errors") == {CONF_CONTROLLER_NAME: "name_in_use"}
        recovered = await manager.async_configure(edit["flow_id"], rename)
        assert recovered.get("type") in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT)


async def test_import_flow_creates_yaml_entry(hass: HomeAssistant) -> None:
    config = {CONF_CONTROLLER_NAME: "YAML Controller", CONF_LIGHTS: [], CONF_INTERVAL: 45}
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data=config)
    entry = _created_entry(result)
    assert entry.unique_id == "al_controller_YAML Controller"
    assert entry.options[CONF_INTERVAL] == 45
    assert any(subentry.subentry_type == SUBENTRY_TYPE_CONTROLLER for subentry in entry.subentries.values())


async def test_import_flow_does_not_replace_ui_entry(hass: HomeAssistant) -> None:
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], user_input=CONTROLLER_INPUT)
    entry = _created_entry(result)
    assert entry.unique_id == "al_controller_Living Room"

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_IMPORT},
        data={CONF_CONTROLLER_NAME: entry.title, CONF_LIGHTS: [], CONF_INTERVAL: 45},
    )
    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "already_configured"
    assert entry.options[CONF_INTERVAL] == DEFAULT_INTERVAL


async def test_import_flow_creates_single_simulated_entry(hass: HomeAssistant) -> None:
    config = {"entry_type": ENTRY_TYPE_SIMULATED}
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data=config)
    entry = _created_entry(result)
    assert entry.unique_id == ENTRY_TYPE_SIMULATED
    assert not entry.supports_options
    assert entry.supported_subentry_types == {}

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data=config)
    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "already_configured"


async def _create_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=AdaptiveLightingConfigFlow.VERSION,
        minor_version=AdaptiveLightingConfigFlow.MINOR_VERSION,
        title="Living Room",
        data={CONF_CONTROLLER_NAME: "Living Room"},
        options={
            CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
            CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
            CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
            CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
            CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
            CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
            CONF_TRANSITION: DEFAULT_TRANSITION,
            CONF_INTERVAL: DEFAULT_INTERVAL,
            CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
        },
    )
    entry.add_to_hass(hass)
    return entry


async def _create_entry_with_light_subentry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=AdaptiveLightingConfigFlow.VERSION,
        minor_version=AdaptiveLightingConfigFlow.MINOR_VERSION,
        title="Living Room",
        data={CONF_CONTROLLER_NAME: "Living Room"},
        options={
            CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
            CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
            CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
            CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
            CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
            CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
            CONF_TRANSITION: DEFAULT_TRANSITION,
            CONF_INTERVAL: DEFAULT_INTERVAL,
            CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
        },
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_CONTROLLER,
                "title": CONTROLLER_SUBENTRY_TITLE,
                "unique_id": None,
                "data": {},
            },
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Kitchen",
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: "light.kitchen"},
            },
        ],
    )
    entry.add_to_hass(hass)
    return entry


def _setup_group_light(
    hass: HomeAssistant,
    *,
    entity_id: str = "light.group_x",
    object_id: str = "group_x",
    members: list[str] | None = None,
) -> str:
    entity_reg = er.async_get(hass)
    entity_reg.async_get_or_create(
        "light",
        "group",
        object_id,
        suggested_object_id=object_id,
    )
    member_ids = members if members is not None else ["light.a"]
    for member in member_ids:
        if hass.states.get(member) is None:
            hass.states.async_set(member, "off", {})
    hass.states.async_set(entity_id, "on", {ATTR_ENTITY_ID: member_ids})
    return entity_id


async def test_options_flow_saves_changes(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result.get("type") == FlowResultType.FORM
    assert result.get("step_id") == "init"

    updated = {
        **_OPTIONS_SECTIONED,
        "general": {**_OPTIONS_SECTIONED["general"], CONF_ADAPT_MODE: AdaptMode.ADAPT_ALL},
    }
    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input=updated)
    assert result.get("type") == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_ADAPT_MODE] == AdaptMode.ADAPT_ALL


async def test_options_flow_renames_controller(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)

    updated = {
        **_OPTIONS_SECTIONED,
        "general": {**_OPTIONS_SECTIONED["general"], CONF_CONTROLLER_NAME: "Bedroom"},
    }
    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input=updated)
    assert result.get("type") == FlowResultType.CREATE_ENTRY
    assert entry.title == "Bedroom"


async def test_options_flow_empty_name_returns_error(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)

    updated = {
        **_OPTIONS_SECTIONED,
        "general": {**_OPTIONS_SECTIONED["general"], CONF_CONTROLLER_NAME: ""},
    }
    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input=updated)
    assert result.get("type") == FlowResultType.FORM
    errors = result.get("errors")
    assert errors is not None
    assert errors[CONF_CONTROLLER_NAME] == "name_required"
    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input=_OPTIONS_SECTIONED)
    assert result.get("type") is FlowResultType.CREATE_ENTRY


async def test_config_flow_creates_controller_subentry_first(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=CONTROLLER_INPUT)
    assert result.get("type") == FlowResultType.CREATE_ENTRY

    entry_result = result.get("result")
    assert entry_result is not None
    entry = hass.config_entries.async_get_entry(entry_result.entry_id)
    assert entry is not None
    subentries = list(entry.subentries.values())
    assert len(subentries) >= 1
    assert subentries[0].subentry_type == SUBENTRY_TYPE_CONTROLLER
    assert subentries[0].title == CONTROLLER_SUBENTRY_TITLE


async def test_light_subentry_offers_split_for_group_entity(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    group_entity_id = _setup_group_light(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(group_entity_id),
    )

    assert result.get("type") == FlowResultType.MENU
    assert result.get("step_id") == "confirm_split"
    menu_options = result.get("menu_options") or []
    assert "confirm" in menu_options
    assert "abort" in menu_options
    placeholders = result.get("description_placeholders") or {}
    assert placeholders.get("group") == group_entity_id


async def test_light_subentry_auto_split_creates_subentries_per_member(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    group_entity_id = _setup_group_light(hass, members=["light.member_a", "light.member_b"])

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(group_entity_id),
    )
    assert result.get("type") == FlowResultType.MENU
    assert result.get("step_id") == "confirm_split"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={"next_step_id": "confirm"},
    )

    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "auto_split_complete"
    assert (result.get("description_placeholders") or {}).get("count") == "2"

    light_subentries = [s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_LIGHT]
    light_ids = {s.data.get(CONF_LIGHT_ENTITY_ID) for s in light_subentries}
    assert "light.member_a" in light_ids
    assert "light.member_b" in light_ids


async def test_light_subentry_auto_split_skips_already_attached_members(hass: HomeAssistant) -> None:
    entry = await _create_entry_with_light_subentry(hass)
    group_entity_id = _setup_group_light(hass, members=["light.kitchen", "light.member_new"])

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(group_entity_id),
    )
    assert result.get("type") == FlowResultType.MENU
    assert result.get("step_id") == "confirm_split"
    placeholders = result.get("description_placeholders") or {}
    assert "light.member_new" in placeholders.get("members_to_add", "")
    skipped_section = placeholders.get("skipped_section", "")
    assert "light.kitchen" in skipped_section
    assert "Living Room" in skipped_section

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={"next_step_id": "confirm"},
    )

    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "auto_split_complete"
    assert (result.get("description_placeholders") or {}).get("count") == "1"

    light_ids = {
        s.data.get(CONF_LIGHT_ENTITY_ID) for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_LIGHT
    }
    assert "light.kitchen" in light_ids
    assert "light.member_new" in light_ids
    assert sum(1 for v in light_ids if v == "light.kitchen") == 1


async def test_light_subentry_auto_split_abort_creates_no_subentries(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    group_entity_id = _setup_group_light(hass, members=["light.member_a", "light.member_b"])

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(group_entity_id),
    )
    assert result.get("type") == FlowResultType.MENU

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={"next_step_id": "abort"},
    )

    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "split_aborted"

    light_subentries = [s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_LIGHT]
    assert light_subentries == []


async def test_light_subentry_auto_split_aborts_when_all_members_attached(
    hass: HomeAssistant,
) -> None:
    entry = await _create_entry_with_light_subentry(hass)
    group_entity_id = _setup_group_light(hass, members=["light.kitchen"])

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(group_entity_id),
    )

    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "auto_split_all_attached_elsewhere"
    placeholders = result.get("description_placeholders") or {}
    assert placeholders.get("group") == group_entity_id
    assert "light.kitchen" in placeholders.get("members_with_owners", "")
    assert "Living Room" in placeholders.get("members_with_owners", "")


async def test_light_subentry_multi_pick_creates_subentries_per_light(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(["light.alpha", "light.beta", "light.gamma"]),
    )
    assert result.get("type") == FlowResultType.MENU
    assert result.get("step_id") == "confirm_split_no_group"
    placeholders = result.get("description_placeholders") or {}
    assert placeholders.get("group") == "3 selected"
    assert placeholders.get("total") == "3"
    members_to_add = placeholders.get("members_to_add", "")
    assert "light.alpha" in members_to_add
    assert "light.beta" in members_to_add
    assert "light.gamma" in members_to_add

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={"next_step_id": "confirm"},
    )
    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "auto_split_complete"
    assert (result.get("description_placeholders") or {}).get("count") == "3"

    light_ids = {
        s.data.get(CONF_LIGHT_ENTITY_ID) for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_LIGHT
    }
    assert light_ids == {"light.alpha", "light.beta", "light.gamma"}


@pytest.mark.parametrize("with_area", [False, True])
async def test_light_subentry_single_pick_fast_path_creates_directly(hass: HomeAssistant, with_area: bool) -> None:
    entry = await _create_entry(hass)
    owner = MockConfigEntry(domain="test")
    owner.add_to_hass(hass)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(config_entry_id=owner.entry_id, identifiers={("test", "solo")})
    if with_area:
        area = ar.async_get(hass).async_create("Kitchen")
        devices.async_update_device(device.id, area_id=area.id)
    entities = er.async_get(hass)
    light = entities.async_get_or_create(
        "light", "test", "solo", suggested_object_id="solo", config_entry=owner, device_id=device.id
    )
    entities.async_update_entity(light.entity_id, name="Pendant")

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(["light.solo"]),
    )

    assert result.get("type") == FlowResultType.CREATE_ENTRY
    light_ids = {
        s.data.get(CONF_LIGHT_ENTITY_ID) for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_LIGHT
    }
    assert light_ids == {"light.solo"}
    title = "Pendant · Kitchen" if with_area else "Pendant"
    assert any(subentry.title == title for subentry in entry.subentries.values())


async def test_light_subentry_multi_pick_propagates_overrides_to_each_light(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(
            ["light.alpha", "light.beta"],
            override_min_brightness=10,
            override_max_brightness=70,
        ),
    )
    assert result.get("type") == FlowResultType.MENU

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={"next_step_id": "confirm"},
    )
    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "auto_split_complete"

    light_subentries = [s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_LIGHT]
    by_id = {s.data[CONF_LIGHT_ENTITY_ID]: s.data for s in light_subentries}
    assert set(by_id) == {"light.alpha", "light.beta"}
    for data in by_id.values():
        assert data[CONF_OVERRIDE_MIN_BRIGHTNESS] == 10
        assert data[CONF_OVERRIDE_MAX_BRIGHTNESS] == 70


async def test_light_subentry_multi_pick_dedupes_already_attached(hass: HomeAssistant) -> None:
    entry = await _create_entry_with_light_subentry(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(["light.kitchen", "light.new_one"]),
    )
    assert result.get("type") == FlowResultType.MENU
    placeholders = result.get("description_placeholders") or {}
    assert "light.new_one" in placeholders.get("members_to_add", "")
    skipped_section = placeholders.get("skipped_section", "")
    assert "light.kitchen" in skipped_section


async def test_light_subentry_empty_pick_returns_error(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={
            "light": {CONF_LIGHT_ENTITY_ID: []},
            "control_mode": {},
            "manual_adjust": {},
            "brightness_adaptation": {},
            "color_adaptation": {},
            "turn_on_behavior": {},
        },
    )

    assert result.get("type") == FlowResultType.FORM
    errors = result.get("errors")
    assert errors is not None
    assert errors[CONF_LIGHT_ENTITY_ID] == "no_lights_selected"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_light_subentry_input("light.kitchen")
    )
    assert result.get("type") is FlowResultType.CREATE_ENTRY


async def test_light_subentry_reconfigure_does_not_auto_split_group_entity(
    hass: HomeAssistant,
) -> None:
    entry = await _create_entry_with_light_subentry(hass)
    group_entity_id = _setup_group_light(hass)
    subentry_id = next(
        subentry_id
        for subentry_id, subentry in entry.subentries.items()
        if subentry.subentry_type == SUBENTRY_TYPE_LIGHT
    )

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id, "subentry_id": subentry_id},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(group_entity_id, multiple=False),
    )

    assert result.get("type") == FlowResultType.FORM
    errors = result.get("errors")
    assert errors is not None
    assert errors["light_entity_id"] == "light_is_group"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_light_subentry_input("light.dining_room", multiple=False)
    )
    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "reconfigure_successful"


@pytest.mark.parametrize("same_controller", [False, True])
async def test_light_subentry_reconfigure_recovers_after_attached_light(
    hass: HomeAssistant, same_controller: bool
) -> None:
    entry = await _create_entry_with_light_subentry(hass)
    subentry_id = next(
        subentry_id
        for subentry_id, subentry in entry.subentries.items()
        if subentry.subentry_type == SUBENTRY_TYPE_LIGHT
    )
    owner = entry if same_controller else await _create_entry(hass)
    hass.config_entries.async_add_subentry(
        owner,
        ConfigSubentry(
            subentry_type=SUBENTRY_TYPE_LIGHT,
            title="Hall",
            unique_id=None,
            data=MappingProxyType({CONF_LIGHT_ENTITY_ID: "light.hall"}),
        ),
    )

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id, "subentry_id": subentry_id},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_light_subentry_input("light.hall", multiple=False)
    )
    assert result.get("type") is FlowResultType.FORM
    assert result.get("errors") == {CONF_LIGHT_ENTITY_ID: "light_already_attached"}

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input=_light_subentry_input("light.kitchen", multiple=False)
    )
    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "reconfigure_successful"
    assert entry.subentries[subentry_id].data[CONF_LIGHT_ENTITY_ID] == "light.kitchen"


async def test_light_subentry_reconfigure_saves_flat_data(hass: HomeAssistant) -> None:
    entry = await _create_entry_with_light_subentry(hass)
    subentry_id = next(
        existing_subentry_id
        for existing_subentry_id, subentry in entry.subentries.items()
        if subentry.subentry_type == SUBENTRY_TYPE_LIGHT
    )

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id, "subentry_id": subentry_id},
    )
    assert result.get("type") == FlowResultType.FORM
    assert result.get("step_id") == "reconfigure"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(
            "light.dining_room",
            override_min_brightness=5,
            override_max_brightness=80,
            multiple=False,
        ),
    )

    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "reconfigure_successful"
    subentry = entry.subentries[subentry_id]
    assert "light" not in subentry.data
    assert "control_mode" not in subentry.data
    assert "manual_adjust" not in subentry.data
    assert "brightness_adaptation" not in subentry.data
    assert "color_adaptation" not in subentry.data
    assert "turn_on_behavior" not in subentry.data
    assert subentry.data[CONF_LIGHT_ENTITY_ID] == "light.dining_room"
    assert subentry.data[CONF_OVERRIDE_MIN_BRIGHTNESS] == 5
    assert subentry.data[CONF_OVERRIDE_MAX_BRIGHTNESS] == 80


async def test_light_subentry_auto_split_propagates_form_data_to_each_member(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    group_entity_id = _setup_group_light(hass, members=["light.member_a", "light.member_b"])

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(
            group_entity_id,
            override_min_brightness=5,
            override_max_brightness=80,
        ),
    )
    assert result.get("type") == FlowResultType.MENU

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input={"next_step_id": "confirm"},
    )
    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "auto_split_complete"

    light_subentries = [s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_LIGHT]
    by_id = {s.data[CONF_LIGHT_ENTITY_ID]: s.data for s in light_subentries}
    assert set(by_id) == {"light.member_a", "light.member_b"}
    for member_id, data in by_id.items():
        assert data[CONF_LIGHT_ENTITY_ID] == member_id
        assert data[CONF_OVERRIDE_MIN_BRIGHTNESS] == 5
        assert data[CONF_OVERRIDE_MAX_BRIGHTNESS] == 80


async def test_light_subentry_auto_split_reports_owning_controller_when_all_attached_elsewhere(
    hass: HomeAssistant,
) -> None:
    other_entry = await _create_entry_with_light_subentry(hass)
    target_entry = MockConfigEntry(
        domain=DOMAIN,
        version=AdaptiveLightingConfigFlow.VERSION,
        minor_version=AdaptiveLightingConfigFlow.MINOR_VERSION,
        title="Bedroom",
        data={CONF_CONTROLLER_NAME: "Bedroom"},
        options={
            CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
            CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
            CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
            CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
            CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
            CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
            CONF_TRANSITION: DEFAULT_TRANSITION,
            CONF_INTERVAL: DEFAULT_INTERVAL,
            CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
        },
    )
    target_entry.add_to_hass(hass)
    group_entity_id = _setup_group_light(hass, members=["light.kitchen"])

    result = await hass.config_entries.subentries.async_init(
        (target_entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(group_entity_id),
    )

    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "auto_split_all_attached_elsewhere"
    placeholders = result.get("description_placeholders") or {}
    members_with_owners = placeholders.get("members_with_owners", "")
    assert "light.kitchen" in members_with_owners
    assert other_entry.title in members_with_owners

    target_lights = [s for s in target_entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_LIGHT]
    assert target_lights == []


async def test_light_subentry_auto_split_skipped_section_shows_other_controller_owner(
    hass: HomeAssistant,
) -> None:
    other_entry = await _create_entry_with_light_subentry(hass)
    target_entry = MockConfigEntry(
        domain=DOMAIN,
        version=AdaptiveLightingConfigFlow.VERSION,
        minor_version=AdaptiveLightingConfigFlow.MINOR_VERSION,
        title="Bedroom",
        data={CONF_CONTROLLER_NAME: "Bedroom"},
        options={
            CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
            CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
            CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
            CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
            CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
            CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
            CONF_TRANSITION: DEFAULT_TRANSITION,
            CONF_INTERVAL: DEFAULT_INTERVAL,
            CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
        },
    )
    target_entry.add_to_hass(hass)
    group_entity_id = _setup_group_light(hass, members=["light.kitchen", "light.member_new"])

    result = await hass.config_entries.subentries.async_init(
        (target_entry.entry_id, SUBENTRY_TYPE_LIGHT),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        user_input=_light_subentry_input(group_entity_id),
    )

    assert result.get("type") == FlowResultType.MENU
    placeholders = result.get("description_placeholders") or {}
    skipped_section = placeholders.get("skipped_section", "")
    assert "light.kitchen" in skipped_section
    assert other_entry.title in skipped_section
    assert "light.member_new" in placeholders.get("members_to_add", "")


async def test_reconfigure_flow_saves_changes(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    assert result.get("type") == FlowResultType.FORM
    assert result.get("step_id") == "reconfigure"

    updated = {
        **_OPTIONS_SECTIONED,
        "brightness_adaptation": {
            **_OPTIONS_SECTIONED["brightness_adaptation"],
            CONF_MIN_BRIGHTNESS: 5,
            CONF_MAX_BRIGHTNESS: 80,
        },
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=updated)
    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "reconfigure_successful"
    assert entry.options[CONF_MIN_BRIGHTNESS] == 5
    assert entry.options[CONF_MAX_BRIGHTNESS] == 80
    await hass.async_block_till_done()


async def test_reconfigure_flow_renames_controller(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    updated = {
        **_OPTIONS_SECTIONED,
        "general": {**_OPTIONS_SECTIONED["general"], CONF_CONTROLLER_NAME: "Bedroom"},
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=updated)
    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "reconfigure_successful"
    assert entry.title == "Bedroom"
    await hass.async_block_till_done()


async def test_reconfigure_flow_empty_name_returns_error(hass: HomeAssistant) -> None:
    entry = await _create_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    updated = {
        **_OPTIONS_SECTIONED,
        "general": {**_OPTIONS_SECTIONED["general"], CONF_CONTROLLER_NAME: ""},
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=updated)
    assert result.get("type") == FlowResultType.FORM
    errors = result.get("errors")
    assert errors is not None
    assert errors[CONF_CONTROLLER_NAME] == "name_required"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=_OPTIONS_SECTIONED)
    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "reconfigure_successful"


async def test_config_flow_daylight_control_defaults_stored(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=CONTROLLER_INPUT)
    assert result.get("type") == FlowResultType.CREATE_ENTRY
    options = result.get("options") or {}
    assert options[CONF_DAYLIGHT_MIN] == {"hours": 8, "minutes": 0, "seconds": 0}
    assert options[CONF_DAYLIGHT_MAX] == {"hours": 16, "minutes": 0, "seconds": 0}
    assert options[CONF_MORNING_RAMP_MIN] == {"hours": 0, "minutes": 20, "seconds": 0}
    assert options[CONF_MORNING_RAMP_MAX] == {"hours": 1, "minutes": 30, "seconds": 0}
    assert options[CONF_EVENING_RAMP_MIN] == {"hours": 1, "minutes": 0, "seconds": 0}
    assert options[CONF_EVENING_RAMP_MAX] == {"hours": 4, "minutes": 0, "seconds": 0}


@pytest.mark.parametrize(
    ("durations", "key", "error"),
    [
        ({CONF_DAYLIGHT_MIN: 15, CONF_DAYLIGHT_MAX: 8}, CONF_DAYLIGHT_MIN, "daylight_min_exceeds_max"),
        ({CONF_MORNING_RAMP_MIN: 2, CONF_MORNING_RAMP_MAX: 1}, CONF_MORNING_RAMP_MIN, "daylight_min_exceeds_max"),
        ({CONF_EVENING_RAMP_MIN: 5, CONF_EVENING_RAMP_MAX: 2}, CONF_EVENING_RAMP_MIN, "daylight_min_exceeds_max"),
        ({CONF_DAYLIGHT_MAX: 25}, CONF_DAYLIGHT_MAX, "daylight_duration_out_of_range"),
        ({CONF_MORNING_RAMP_MAX: 13}, CONF_MORNING_RAMP_MAX, "daylight_duration_out_of_range"),
    ],
)
async def test_config_flow_recovers_from_invalid_durations(
    hass: HomeAssistant, durations: dict[str, int], key: str, error: str
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    bad_input = {
        **CONTROLLER_INPUT,
        "daily_cycle": {
            **CONTROLLER_INPUT["daily_cycle"],
            **{name: {"hours": hours} for name, hours in durations.items()},
        },
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=bad_input)
    assert result.get("type") is FlowResultType.FORM
    assert (result.get("errors") or {}).get(key) == error

    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=CONTROLLER_INPUT)
    assert _created_entry(result).unique_id == "al_controller_Living Room"


async def test_reconfigure_flow_old_minute_float_options_normalized_to_dict(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=AdaptiveLightingConfigFlow.VERSION,
        minor_version=AdaptiveLightingConfigFlow.MINOR_VERSION,
        title="Living Room",
        data={CONF_CONTROLLER_NAME: "Living Room"},
        options={
            CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
            CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
            CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
            CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
            CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
            CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
            CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
            CONF_TRANSITION: DEFAULT_TRANSITION,
            CONF_INTERVAL: DEFAULT_INTERVAL,
            CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
            CONF_DAYLIGHT_MIN: 480.0,
            CONF_DAYLIGHT_MAX: 960.0,
            CONF_MORNING_RAMP_MIN: 20.0,
            CONF_MORNING_RAMP_MAX: 90.0,
            CONF_EVENING_RAMP_MIN: 60.0,
            CONF_EVENING_RAMP_MAX: 240.0,
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    assert result.get("type") == FlowResultType.FORM
    assert result.get("step_id") == "reconfigure"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=_OPTIONS_SECTIONED)
    assert result.get("type") == FlowResultType.ABORT
    assert result.get("reason") == "reconfigure_successful"
    assert entry.options[CONF_DAYLIGHT_MIN] == {"hours": 8, "minutes": 0, "seconds": 0}


@pytest.mark.parametrize(
    ("value", "minutes"),
    [(timedelta(minutes=11), 11), ({"minutes": "invalid"}, 5)],
)
def test_duration_selector_accepts_timedelta_or_uses_fallback(value: object, minutes: int) -> None:
    assert _duration_selector_default(value, timedelta(minutes=5)) == {"hours": 0, "minutes": minutes, "seconds": 0}


@pytest.mark.parametrize("value", [float("inf"), {"seconds": float("nan")}, {"minutes": "bad"}, 10**400])
def test_invalid_legacy_duration_can_be_replaced(value: object) -> None:
    errors: dict[str, str] = {}
    settings = _flatten_sections({CONF_DAYLIGHT_MIN: value})
    _validate_daylight_control(settings, errors)
    assert errors == {CONF_DAYLIGHT_MIN: "daylight_duration_out_of_range"}
    errors.clear()
    _validate_daylight_control({CONF_DAYLIGHT_MIN: {"hours": 2}}, errors)
    assert not errors


async def test_confirmation_menu_without_light_selection_aborts() -> None:
    flow = LightSubentryFlow()
    flow.flow_id = "confirm-without-selection"
    flow.handler = ("controller", SUBENTRY_TYPE_LIGHT)
    result = await flow.async_step_confirm_split()
    assert result.get("reason") == "auto_split_no_new_members"
