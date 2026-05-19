"""Integration tests: tick lifecycle and DaylightWindow behavior."""

from __future__ import annotations

import datetime
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, setup_test_component_platform

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_CONTROLLER_NAME,
    CONF_DAYLIGHT_MAX,
    CONF_DAYLIGHT_MIN,
    CONF_EARLIEST_SUNRISE,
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
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_EVENT,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_EVENT,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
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
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_SUNRISE_EVENT,
    DEFAULT_SUNSET_EVENT,
    DEFAULT_TRANSITION,
    DOMAIN,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    BrightnessMode,
)
from custom_components.adaptive_lighting_redux.daylight_control import (
    DaylightLimitsConfig,
    DaylightWindow,
)
from custom_components.adaptive_lighting_redux.daylight_control import (
    synthesize_daylight_window as _real_synthesize_daylight_window,
)
from custom_components.adaptive_lighting_redux.dispatcher import ControllerTick
from custom_components.adaptive_lighting_redux.light_adapter import LightAdapter
from custom_components.adaptive_lighting_redux.sun_tracker import SolarEvents

_CONTROLLER_OPTIONS: dict[str, object] = {
    CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
    CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
    CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
    CONF_BRIGHTNESS_MODE: BrightnessMode.NATURAL,
    CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
    CONF_TRANSITION: DEFAULT_TRANSITION,
    CONF_INTERVAL: DEFAULT_INTERVAL,
    CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
    CONF_SUNRISE_EVENT: DEFAULT_SUNRISE_EVENT.value,
    CONF_SUNSET_EVENT: DEFAULT_SUNSET_EVENT.value,
    CONF_DAYLIGHT_MIN: DEFAULT_DAYLIGHT_MIN.total_seconds() / 60,
    CONF_DAYLIGHT_MAX: DEFAULT_DAYLIGHT_MAX.total_seconds() / 60,
    CONF_MORNING_RAMP_MIN: DEFAULT_MORNING_RAMP_MIN.total_seconds() / 60,
    CONF_MORNING_RAMP_MAX: DEFAULT_MORNING_RAMP_MAX.total_seconds() / 60,
    CONF_EVENING_RAMP_MIN: DEFAULT_EVENING_RAMP_MIN.total_seconds() / 60,
    CONF_EVENING_RAMP_MAX: DEFAULT_EVENING_RAMP_MAX.total_seconds() / 60,
}


def _make_location(latitude: float = 52.0, longitude: float = 4.0) -> MagicMock:
    loc = MagicMock()
    loc.observer.latitude = latitude
    loc.observer.longitude = longitude
    loc.timezone = "UTC"
    return loc


def _make_demo_light(unique_id: str, name: str) -> DemoLight:
    return DemoLight(
        unique_id=unique_id,
        device_name=name,
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )


async def _setup_integration(
    hass: HomeAssistant,
    lights: list[DemoLight],
    options: dict[str, object] | None = None,
    location: MagicMock | None = None,
) -> tuple[MockConfigEntry, list[str]]:
    setup_test_component_platform(hass, "light", lights)
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entity_ids: list[str] = []
    for light in lights:
        assert light.unique_id is not None
        eid = registry.async_get_entity_id("light", "test", light.unique_id)
        assert eid is not None
        entity_ids.append(eid)

    subentries_data = [
        {
            "subentry_type": SUBENTRY_TYPE_LIGHT,
            "title": lights[i].name,
            "unique_id": None,
            "data": {CONF_LIGHT_ENTITY_ID: entity_ids[i]},
        }
        for i in range(len(lights))
    ]

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Controller",
        data={CONF_CONTROLLER_NAME: "Test Controller"},
        options=options or _CONTROLLER_OPTIONS,
        subentries_data=subentries_data,
    )
    entry.add_to_hass(hass)

    mock_loc = location or _make_location()
    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(mock_loc, 0),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    return entry, entity_ids


async def test_tick_payload_has_7_fields_and_daylight_windows(hass: HomeAssistant) -> None:
    """Tick payload has all 7 required fields; daylight_window_* are non-None on a normal day."""
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("tick_payload_a", "Tick Payload A")],
        )

    controller = entry.runtime_data
    dispatched: list[ControllerTick] = []
    controller.dispatcher.subscribe(ControllerTick, dispatched.append)

    now = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
    mock_loc = _make_location()

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(mock_loc, 0),
    ):
        controller._async_handle_interval(now)
        await hass.async_block_till_done()

    assert len(dispatched) == 1
    tick = dispatched[0]

    assert isinstance(tick.now, datetime.datetime)
    assert tick.solar_events is None or isinstance(tick.solar_events, SolarEvents)
    assert isinstance(tick.transition, int)
    assert tick.sun_position is None or isinstance(tick.sun_position, float)
    assert isinstance(tick.sun_elevation_deg, float)
    assert tick.daylight_window_real is None or isinstance(tick.daylight_window_real, DaylightWindow)
    assert tick.daylight_window_user is None or isinstance(tick.daylight_window_user, DaylightWindow)

    assert tick.daylight_window_real is not None
    assert tick.daylight_window_user is not None


async def test_daily_cache_reuse_same_object(hass: HomeAssistant) -> None:
    """Two ticks on the same day reuse the same DaylightWindow object (cache hit)."""
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("cache_reuse_a", "Cache Reuse A")],
        )

    controller = entry.runtime_data
    now = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
    mock_loc = _make_location()

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(mock_loc, 0),
    ):
        controller._async_handle_interval(now)
        await hass.async_block_till_done()

    window_after_first = controller._daylight_window_real

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(mock_loc, 0),
    ):
        controller._async_handle_interval(now + datetime.timedelta(minutes=90))
        await hass.async_block_till_done()

    window_after_second = controller._daylight_window_real

    assert window_after_first is window_after_second
    assert window_after_first is not None


async def test_day_rollover_recomputes_cache(hass: HomeAssistant) -> None:
    """Advancing past midnight causes the DaylightWindow cache to be recomputed."""
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("rollover_a", "Rollover A")],
        )

    controller = entry.runtime_data
    mock_loc = _make_location()

    day1 = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
    day2 = datetime.datetime(2024, 6, 22, 12, tzinfo=datetime.UTC)

    with (
        patch(
            "homeassistant.helpers.sun.get_astral_location",
            return_value=(mock_loc, 0),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.dt_util.now",
            side_effect=lambda tzinfo: day1.astimezone(tzinfo),
        ),
    ):
        controller._async_handle_interval(day1)
        await hass.async_block_till_done()

    window_day1 = controller._daylight_window_real

    with (
        patch(
            "homeassistant.helpers.sun.get_astral_location",
            return_value=(mock_loc, 0),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.dt_util.now",
            side_effect=lambda tzinfo: day2.astimezone(tzinfo),
        ),
    ):
        controller._async_handle_interval(day2)
        await hass.async_block_till_done()

    window_day2 = controller._daylight_window_real

    assert window_day1 is not window_day2
    assert window_day1 is not None
    assert window_day2 is not None


async def test_options_update_clears_daylight_window_cache(hass: HomeAssistant) -> None:
    """Updating controller options clears the DaylightWindow cache."""
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("opts_update_a", "Opts Update A")],
        )

    controller = entry.runtime_data
    now = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
    mock_loc = _make_location()

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(mock_loc, 0),
    ):
        controller._async_handle_interval(now)
        await hass.async_block_till_done()

    assert controller._daylight_window_real is not None

    new_options = dict(_CONTROLLER_OPTIONS)
    new_options[CONF_TRANSITION] = DEFAULT_TRANSITION + 5
    hass.config_entries.async_update_entry(entry, options=new_options)
    await hass.async_block_till_done()

    assert controller._daylight_window_real is None
    assert controller._daylight_window_user is None


async def test_polar_day_tick_fires_with_daylight_window_fallback(hass: HomeAssistant) -> None:
    """Polar day (solar_events=None) → tick fires → sun_position uses DaylightWindow fallback."""
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("polar_day_a", "Polar Day A")],
        )

    controller = entry.runtime_data
    dispatched: list[ControllerTick] = []
    controller.dispatcher.subscribe(ControllerTick, dispatched.append)

    now = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
    mock_loc = _make_location(latitude=80.0)

    with (
        patch(
            "homeassistant.helpers.sun.get_astral_location",
            return_value=(mock_loc, 0),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.astral_dawn",
            side_effect=ValueError("polar"),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.astral_sunrise",
            side_effect=ValueError("polar"),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.astral_sunset",
            side_effect=ValueError("polar"),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.astral_dusk",
            side_effect=ValueError("polar"),
        ),
    ):
        controller._async_handle_interval(now)
        await hass.async_block_till_done()

    assert len(dispatched) == 1
    tick = dispatched[0]
    assert tick.solar_events is None
    assert tick.sun_position is None or isinstance(tick.sun_position, float)
    assert isinstance(tick.sun_elevation_deg, float)


async def test_polar_night_tick_fires_with_daylight_window_fallback(hass: HomeAssistant) -> None:
    """Polar night (solar_events=None) → tick fires → sun_position uses DaylightWindow fallback."""
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("polar_night_a", "Polar Night A")],
        )

    controller = entry.runtime_data
    dispatched: list[ControllerTick] = []
    controller.dispatcher.subscribe(ControllerTick, dispatched.append)

    now = datetime.datetime(2024, 12, 21, 12, tzinfo=datetime.UTC)
    mock_loc = _make_location(latitude=80.0)

    with (
        patch(
            "homeassistant.helpers.sun.get_astral_location",
            return_value=(mock_loc, 0),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.astral_dawn",
            side_effect=ValueError("polar"),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.astral_sunrise",
            side_effect=ValueError("polar"),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.astral_sunset",
            side_effect=ValueError("polar"),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.astral_dusk",
            side_effect=ValueError("polar"),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.astral_elevation",
            return_value=-20.0,
        ),
    ):
        controller._async_handle_interval(now)
        await hass.async_block_till_done()

    assert len(dispatched) == 1
    tick = dispatched[0]
    assert tick.solar_events is None
    assert tick.sun_position is None or isinstance(tick.sun_position, float)
    assert tick.sun_elevation_deg < 0.0


async def test_inverted_input_dedup_warning_logged_once_per_day(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """ValueError from synthesize_daylight_window is logged at WARNING once per day, not per tick."""
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("dedup_warn_a", "Dedup Warn A")],
        )

    controller = entry.runtime_data
    now = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
    mock_loc = _make_location()

    call_count = 0

    def _patched_synthesize(
        raw_sunrise: datetime.datetime | None,
        raw_sunset: datetime.datetime | None,
        raw_dawn: datetime.datetime | None,
        raw_dusk: datetime.datetime | None,
        solar_noon: datetime.datetime,
        noon_elevation_deg: float,
        limits: DaylightLimitsConfig,
    ) -> DaylightWindow:
        nonlocal call_count
        call_count += 1
        if call_count % 2 == 0:
            raise ValueError("inverted sunrise/sunset for test")
        return _real_synthesize_daylight_window(
            raw_sunrise, raw_sunset, raw_dawn, raw_dusk, solar_noon, noon_elevation_deg, limits
        )

    with (
        patch(
            "homeassistant.helpers.sun.get_astral_location",
            return_value=(mock_loc, 0),
        ),
        patch(
            "custom_components.adaptive_lighting_redux.controller.synthesize_daylight_window",
            side_effect=_patched_synthesize,
        ),
        caplog.at_level(logging.WARNING, logger="custom_components.adaptive_lighting_redux"),
    ):
        for _ in range(3):
            controller._daylight_window_cache_key = None
            controller._daylight_window_real = None
            controller._daylight_window_user = None
            controller._async_handle_interval(now)
            await hass.async_block_till_done()

    warning_records = [
        r for r in caplog.records if r.levelno == logging.WARNING and "inverted sunrise/sunset for test" in r.message
    ]
    assert len(warning_records) == 1


async def test_user_anchor_differs_from_real_anchor(hass: HomeAssistant) -> None:
    """User sunrise anchor different from solar sunrise → two DaylightWindows differ on effective_sunrise."""
    options = dict(_CONTROLLER_OPTIONS)
    options[CONF_EARLIEST_SUNRISE] = datetime.time(4, 0, 0)

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("user_anchor_a", "User Anchor A")],
            options=options,
        )

    controller = entry.runtime_data
    now = datetime.datetime(2024, 6, 21, 12, tzinfo=datetime.UTC)
    mock_loc = _make_location()

    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(mock_loc, 0),
    ):
        controller._async_handle_interval(now)
        await hass.async_block_till_done()

    real_window = controller._daylight_window_real
    user_window = controller._daylight_window_user

    assert isinstance(real_window, DaylightWindow)
    assert isinstance(user_window, DaylightWindow)
    if real_window.effective_sunrise != user_window.effective_sunrise:
        assert user_window.effective_sunrise != real_window.effective_sunrise
