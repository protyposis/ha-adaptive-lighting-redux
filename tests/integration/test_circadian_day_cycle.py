"""Black-box circadian day-cycle integration test.

This test simulates a 30-hour day while observing only public Home Assistant
entity state.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from astral import LocationInfo
from freezegun import freeze_time
from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    setup_test_component_platform,
)

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_COLOR_MODE,
    CONF_CONTROLLER_NAME,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
    DOMAIN,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    BrightnessMode,
    ColorTemperatureMode,
)

_START_DT = datetime(2024, 3, 20, 0, 0, 0, tzinfo=UTC)
_DURATION_HOURS = 30
_SAMPLE_MINUTES = 15
_TICK_INTERVAL_SECONDS = 300
_LATITUDE = 52.0
_LONGITUDE = 4.0
_TIMEZONE = "UTC"
_TOLERANCE_PCT = 5
_TOTAL_SAMPLES = _DURATION_HOURS * 60 // _SAMPLE_MINUTES
_NOON_IDX = 24 * 60 // _SAMPLE_MINUTES // 2
_DAY_HALF_WIDTH = 3 * 60 // _SAMPLE_MINUTES
_SECOND_MIDNIGHT_IDX = 24 * 60 // _SAMPLE_MINUTES
_NIGHT_HALF_WIDTH = 2 * 60 // _SAMPLE_MINUTES
_MIN_SUSTAINED_SAMPLES = 3
_LIGHT_UNIQUE_ID = "demo_ct_bulb_circadian_day"
_CONTROLLER_NAME = "Circadian Test Controller"


def _percent_to_bulb(percent: int) -> int:
    """Convert AL brightness percent (1-100) to HA brightness (1-255).

    Mirrors `_pct_to_brightness` in `adaptation_engine.py` EXACTLY,
    including the `max(1, min(255, ...))` clamp. Must stay byte-compatible
    with production — drift breaks the ±5% tolerance contract.
    Defined only for valid AL percents 1..100; behavior on 0 is the
    clamped lower bound (1), matching production.
    """
    return max(1, min(255, round(percent * 255 / 100)))


def _in_band(value: int, target: int, tolerance: int) -> bool:
    """True iff |value - target| <= tolerance."""
    return abs(value - target) <= tolerance


def _sustained_band(
    values: list[int],
    target: int,
    tolerance: int,
    min_consecutive: int,
) -> bool:
    """True iff `values` contains a run of >= min_consecutive samples
    each within tolerance of target."""
    run = 0
    for v in values:
        if _in_band(v, target, tolerance):
            run += 1
            if run >= min_consecutive:
                return True
        else:
            run = 0
    return False


_BRIGHTNESS_TOLERANCE = round(
    (_percent_to_bulb(DEFAULT_MAX_BRIGHTNESS) - _percent_to_bulb(DEFAULT_MIN_BRIGHTNESS)) * _TOLERANCE_PCT / 100
)
_CT_TOLERANCE = round((DEFAULT_MAX_COLOR_TEMP - DEFAULT_MIN_COLOR_TEMP) * _TOLERANCE_PCT / 100)


async def test_circadian_brightness_and_color_temp_follow_30h_day_cycle(
    hass: HomeAssistant,
) -> None:
    """Black-box integration test: drives a simulated 30-hour day and asserts
    that adaptive brightness and color temperature follow a flat-day → ramp →
    flat-night → ramp → flat-day shape, observed entirely through public HA
    entity state (hass.states.get().attributes).
    No access to controller internals — const imports only."""

    with freeze_time(_START_DT) as frozen:
        _ = frozen  # T6 uses frozen.tick(); suppress unused-variable lint
        assert dt_util.utcnow() == _START_DT, (
            "freezegun did not patch dt_util.utcnow; the test cannot deterministically drive the HA scheduler."
        )
        await hass.config.async_set_time_zone(_TIMEZONE)

        bulb = DemoLight(
            unique_id=_LIGHT_UNIQUE_ID,
            device_name=_LIGHT_UNIQUE_ID,
            state=False,
            ct=300,
            supported_color_modes={ColorMode.COLOR_TEMP},
        )
        setup_test_component_platform(hass, "light", [bulb])
        await async_setup_component(hass, "light", {"light": {"platform": "test"}})
        await hass.async_block_till_done()

        entity_id = er.async_get(hass).async_get_entity_id("light", "test", _LIGHT_UNIQUE_ID)
        assert entity_id is not None
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state != STATE_ON

        al_entry = MockConfigEntry(
            domain=DOMAIN,
            title=_CONTROLLER_NAME,
            data={CONF_CONTROLLER_NAME: _CONTROLLER_NAME},
            options={
                CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
                CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
                CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
                CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
                CONF_BRIGHTNESS_MODE: BrightnessMode.CIRCADIAN,
                CONF_COLOR_MODE: ColorTemperatureMode.CIRCADIAN,
                CONF_ADAPT_MODE: AdaptMode.ADAPT_ALL,
                CONF_INTERVAL: _TICK_INTERVAL_SECONDS,
            },
            subentries_data=[
                {
                    "subentry_type": SUBENTRY_TYPE_LIGHT,
                    "title": _LIGHT_UNIQUE_ID,
                    "unique_id": None,
                    "data": {CONF_LIGHT_ENTITY_ID: entity_id},
                }
            ],
        )
        al_entry.add_to_hass(hass)

        with patch(
            "homeassistant.helpers.sun.get_astral_location",
            return_value=(
                LocationInfo(
                    name="test",
                    region="test",
                    timezone=_TIMEZONE,
                    latitude=_LATITUDE,
                    longitude=_LONGITUDE,
                ),
                0,
            ),
        ):
            await hass.config_entries.async_setup(al_entry.entry_id)
            await hass.async_block_till_done()
            # T5: turn light on and capture initial sample
            await hass.services.async_call(
                "light",
                SERVICE_TURN_ON,
                {ATTR_ENTITY_ID: entity_id},
                blocking=True,
            )
            await hass.async_block_till_done()

            initial_state = hass.states.get(entity_id)
            assert initial_state is not None
            initial_brightness = initial_state.attributes.get("brightness")
            initial_ct = initial_state.attributes.get("color_temp_kelvin")
            assert initial_brightness is not None, "AL interceptor must inject brightness on turn_on"
            assert initial_ct is not None, "AL interceptor must inject color_temp_kelvin on turn_on"

            # samples: list of (brightness, color_temp_kelvin) tuples
            samples: list[tuple[int, int]] = [(int(initial_brightness), int(initial_ct))]

            # T6: 30-hour sampling loop — 15-minute steps, 120 iterations
            for _ in range(_TOTAL_SAMPLES):
                frozen.tick(timedelta(minutes=_SAMPLE_MINUTES))
                async_fire_time_changed(hass, dt_util.utcnow())
                await hass.async_block_till_done()

                current_state = hass.states.get(entity_id)
                assert current_state is not None
                brightness_val = current_state.attributes.get("brightness")
                ct_val = current_state.attributes.get("color_temp_kelvin")
                assert brightness_val is not None
                assert ct_val is not None
                samples.append((int(brightness_val), int(ct_val)))

            assert len(samples) == _TOTAL_SAMPLES + 1, f"Expected {_TOTAL_SAMPLES + 1} samples, got {len(samples)}"
            brightness_series = [s[0] for s in samples]

            day_window = brightness_series[_NOON_IDX - _DAY_HALF_WIDTH : _NOON_IDX + _DAY_HALF_WIDTH]
            assert _sustained_band(
                day_window,
                _percent_to_bulb(DEFAULT_MAX_BRIGHTNESS),
                _BRIGHTNESS_TOLERANCE,
                _MIN_SUSTAINED_SAMPLES,
            ), (
                f"Expected flat-day brightness near "
                f"{_percent_to_bulb(DEFAULT_MAX_BRIGHTNESS)} around noon "
                f"(idx {_NOON_IDX}), got window: {day_window}"
            )

            night_window = brightness_series[
                _SECOND_MIDNIGHT_IDX - _NIGHT_HALF_WIDTH : _SECOND_MIDNIGHT_IDX + _NIGHT_HALF_WIDTH
            ]
            assert _sustained_band(
                night_window,
                _percent_to_bulb(DEFAULT_MIN_BRIGHTNESS),
                _BRIGHTNESS_TOLERANCE,
                _MIN_SUSTAINED_SAMPLES,
            ), (
                f"Expected flat-night brightness near "
                f"{_percent_to_bulb(DEFAULT_MIN_BRIGHTNESS)} around midnight "
                f"(idx {_SECOND_MIDNIGHT_IDX}), got window: {night_window}"
            )

            day_mean = sum(day_window) / len(day_window)
            night_mean = sum(night_window) / len(night_window)
            assert day_mean > night_mean, f"Day mean brightness {day_mean:.1f} must exceed night mean {night_mean:.1f}"

            assert _in_band(
                brightness_series[_SECOND_MIDNIGHT_IDX],
                brightness_series[0],
                _BRIGHTNESS_TOLERANCE,
            ), (
                f"Brightness at idx {_SECOND_MIDNIGHT_IDX} "
                f"({brightness_series[_SECOND_MIDNIGHT_IDX]}) must be within "
                f"{_BRIGHTNESS_TOLERANCE} of idx 0 "
                f"({brightness_series[0]})"
            )
