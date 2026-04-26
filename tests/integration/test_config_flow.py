from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_INTERVAL,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_PROFILE_NAME,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_OFFSET,
    CONF_SUNSET_OFFSET,
    CONF_TRANSITION,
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
    AdaptMode,
    BrightnessMode,
)

PROFILE_INPUT = {
    CONF_PROFILE_NAME: "Living Room",
    CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
    CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
    CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
    CONF_BRIGHTNESS_MODE: BrightnessMode.DEFAULT,
    CONF_SUNRISE_OFFSET: DEFAULT_SUNRISE_OFFSET,
    CONF_SUNSET_OFFSET: DEFAULT_SUNSET_OFFSET,
    CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
    CONF_TRANSITION: DEFAULT_TRANSITION,
    CONF_INTERVAL: DEFAULT_INTERVAL,
    CONF_ADAPT_MODE: AdaptMode.ADAPT_UNSPECIFIED,
}


async def test_config_flow_shows_form(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result.get("type") == FlowResultType.FORM
    assert result.get("step_id") == "user"
    assert result.get("errors") == {}


async def test_config_flow_empty_name_returns_error(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={**PROFILE_INPUT, CONF_PROFILE_NAME: ""},
    )
    assert result.get("type") == FlowResultType.FORM
    errors = result.get("errors")
    assert errors is not None
    assert errors[CONF_PROFILE_NAME] == "name_required"


async def test_config_flow_creates_entry(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input=PROFILE_INPUT,
    )
    assert result.get("type") == FlowResultType.CREATE_ENTRY
    assert result.get("title") == "Living Room"
    data = result.get("data")
    assert data is not None
    assert data[CONF_PROFILE_NAME] == "Living Room"


async def test_config_flow_duplicate_name_aborts(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    await hass.config_entries.flow.async_configure(result["flow_id"], user_input=PROFILE_INPUT)

    result2 = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result2 = await hass.config_entries.flow.async_configure(result2["flow_id"], user_input=PROFILE_INPUT)
    assert result2.get("type") == FlowResultType.ABORT
    assert result2.get("reason") == "already_configured"
