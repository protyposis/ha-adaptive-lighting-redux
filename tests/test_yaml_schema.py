"""YAML schema parity tests - assert that YAML import validates fields identically to the UI flow.

Each test pair (accept + reject) locks in one controller-level field's YAML validator.
See docs/audits/schema-parity.md for the rationale.
"""

from __future__ import annotations

from datetime import time, timedelta

import pytest
import voluptuous as vol

from custom_components.adaptive_lighting_redux import _CONTROLLER_YAML_SCHEMA
from custom_components.adaptive_lighting_redux.const import (
    CONF_COLOR_MODE,
    CONF_CONTROLLER_NAME,
    CONF_DAYLIGHT_MAX,
    CONF_DAYLIGHT_MIN,
    CONF_EARLIEST_SUNRISE,
    CONF_EARLIEST_SUNSET,
    CONF_EVENING_RAMP_MAX,
    CONF_EVENING_RAMP_MIN,
    CONF_LATEST_SUNRISE,
    CONF_LATEST_SUNSET,
    CONF_MORNING_RAMP_MAX,
    CONF_MORNING_RAMP_MIN,
    CONF_ROOM_COLOR_NORMALIZATION,
    CONF_SUNRISE_EVENT,
    CONF_SUNSET_EVENT,
    DEFAULT_DAYLIGHT_MAX,
    DEFAULT_DAYLIGHT_MIN,
    DEFAULT_EVENING_RAMP_MAX,
    DEFAULT_EVENING_RAMP_MIN,
    DEFAULT_MORNING_RAMP_MAX,
    DEFAULT_MORNING_RAMP_MIN,
    DEFAULT_ROOM_COLOR_NORMALIZATION,
    DEFAULT_SUNRISE_EVENT,
    DEFAULT_SUNSET_EVENT,
    ColorTemperatureMode,
    SunEventId,
)


def _base() -> dict[str, object]:
    return {CONF_CONTROLLER_NAME: "Test"}


@pytest.mark.parametrize(
    "key",
    [CONF_EARLIEST_SUNRISE, CONF_LATEST_SUNRISE, CONF_EARLIEST_SUNSET, CONF_LATEST_SUNSET],
)
def test_time_field_accepts_valid_hhmm(key: str) -> None:
    result = _CONTROLLER_YAML_SCHEMA({**_base(), key: "07:30"})
    assert result[key] == time(7, 30)


@pytest.mark.parametrize(
    "key",
    [CONF_EARLIEST_SUNRISE, CONF_LATEST_SUNRISE, CONF_EARLIEST_SUNSET, CONF_LATEST_SUNSET],
)
def test_time_field_accepts_valid_hhmmss(key: str) -> None:
    result = _CONTROLLER_YAML_SCHEMA({**_base(), key: "07:30:15"})
    assert result[key] == time(7, 30, 15)


@pytest.mark.parametrize(
    "key",
    [CONF_EARLIEST_SUNRISE, CONF_LATEST_SUNRISE, CONF_EARLIEST_SUNSET, CONF_LATEST_SUNSET],
)
def test_time_field_rejects_garbage(key: str) -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), key: "not-a-time"})


@pytest.mark.parametrize(
    "key",
    [CONF_EARLIEST_SUNRISE, CONF_LATEST_SUNRISE, CONF_EARLIEST_SUNSET, CONF_LATEST_SUNSET],
)
def test_time_field_rejects_out_of_range(key: str) -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), key: "25:00"})


def test_time_field_optional_when_absent() -> None:
    result = _CONTROLLER_YAML_SCHEMA(_base())
    assert CONF_EARLIEST_SUNRISE not in result
    assert CONF_LATEST_SUNRISE not in result
    assert CONF_EARLIEST_SUNSET not in result
    assert CONF_LATEST_SUNSET not in result


def test_room_color_normalization_defaults() -> None:
    result = _CONTROLLER_YAML_SCHEMA(_base())
    assert result[CONF_ROOM_COLOR_NORMALIZATION] is DEFAULT_ROOM_COLOR_NORMALIZATION


def test_room_color_normalization_accepts_bool() -> None:
    result = _CONTROLLER_YAML_SCHEMA({**_base(), CONF_ROOM_COLOR_NORMALIZATION: True})
    assert result[CONF_ROOM_COLOR_NORMALIZATION] is True


def test_room_color_normalization_rejects_garbage() -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_ROOM_COLOR_NORMALIZATION: "maybe"})


@pytest.mark.parametrize("key", [CONF_SUNRISE_EVENT, CONF_SUNSET_EVENT])
def test_sun_event_accepts_valid_anchor(key: str) -> None:
    result = _CONTROLLER_YAML_SCHEMA({**_base(), key: SunEventId.SUNRISE.value})
    assert result[key] == SunEventId.SUNRISE.value


@pytest.mark.parametrize("key", [CONF_SUNRISE_EVENT, CONF_SUNSET_EVENT])
def test_sun_event_rejects_unknown_anchor(key: str) -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), key: "not-an-anchor"})


def test_sun_event_defaults() -> None:
    result = _CONTROLLER_YAML_SCHEMA(_base())
    assert result[CONF_SUNRISE_EVENT] == DEFAULT_SUNRISE_EVENT.value
    assert result[CONF_SUNSET_EVENT] == DEFAULT_SUNSET_EVENT.value


# ── Daylight Control ──────────────────────────────────────────────────────────


def test_daylight_control_defaults() -> None:
    result = _CONTROLLER_YAML_SCHEMA(_base())
    assert result[CONF_DAYLIGHT_MIN] == DEFAULT_DAYLIGHT_MIN.total_seconds() / 60
    assert result[CONF_DAYLIGHT_MAX] == DEFAULT_DAYLIGHT_MAX.total_seconds() / 60
    assert result[CONF_MORNING_RAMP_MIN] == DEFAULT_MORNING_RAMP_MIN.total_seconds() / 60
    assert result[CONF_MORNING_RAMP_MAX] == DEFAULT_MORNING_RAMP_MAX.total_seconds() / 60
    assert result[CONF_EVENING_RAMP_MIN] == DEFAULT_EVENING_RAMP_MIN.total_seconds() / 60
    assert result[CONF_EVENING_RAMP_MAX] == DEFAULT_EVENING_RAMP_MAX.total_seconds() / 60


def test_daylight_control_accepts_valid_full_config() -> None:
    result = _CONTROLLER_YAML_SCHEMA(
        {
            **_base(),
            CONF_DAYLIGHT_MIN: timedelta(hours=6),
            CONF_DAYLIGHT_MAX: timedelta(hours=14),
            CONF_MORNING_RAMP_MIN: timedelta(minutes=15),
            CONF_MORNING_RAMP_MAX: timedelta(hours=1),
            CONF_EVENING_RAMP_MIN: timedelta(minutes=30),
            CONF_EVENING_RAMP_MAX: timedelta(hours=2),
        }
    )
    assert result[CONF_DAYLIGHT_MIN] == 360.0
    assert result[CONF_DAYLIGHT_MAX] == 840.0
    assert result[CONF_MORNING_RAMP_MIN] == 15.0
    assert result[CONF_MORNING_RAMP_MAX] == 60.0
    assert result[CONF_EVENING_RAMP_MIN] == 30.0
    assert result[CONF_EVENING_RAMP_MAX] == 120.0


def test_daylight_min_exceeds_max_rejects() -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_DAYLIGHT_MAX: timedelta(hours=25)})


def test_morning_ramp_max_exceeds_12h_rejects() -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_MORNING_RAMP_MAX: timedelta(hours=13)})


def test_evening_ramp_max_exceeds_12h_rejects() -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_EVENING_RAMP_MAX: timedelta(hours=13)})


def test_daylight_negative_rejects() -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_DAYLIGHT_MIN: timedelta(hours=-1)})


def test_morning_ramp_negative_rejects() -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_MORNING_RAMP_MIN: timedelta(minutes=-5)})


def test_evening_ramp_negative_rejects() -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_EVENING_RAMP_MIN: timedelta(minutes=-5)})


def test_daylight_max_exactly_24h_accepts() -> None:
    result = _CONTROLLER_YAML_SCHEMA({**_base(), CONF_DAYLIGHT_MAX: timedelta(hours=24)})
    assert result[CONF_DAYLIGHT_MAX] == 1440.0


def test_ramp_max_exactly_12h_accepts() -> None:
    result = _CONTROLLER_YAML_SCHEMA({**_base(), CONF_MORNING_RAMP_MAX: timedelta(hours=12)})
    assert result[CONF_MORNING_RAMP_MAX] == 720.0


def test_color_mode_rejects_invalid_value() -> None:
    with pytest.raises(vol.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_COLOR_MODE: "not-a-mode"})


def test_color_mode_accepts_elevation() -> None:
    result = _CONTROLLER_YAML_SCHEMA({**_base(), CONF_COLOR_MODE: ColorTemperatureMode.ELEVATION.value})
    assert result[CONF_COLOR_MODE] == ColorTemperatureMode.ELEVATION.value


def test_color_mode_accepts_circadian() -> None:
    result = _CONTROLLER_YAML_SCHEMA({**_base(), CONF_COLOR_MODE: ColorTemperatureMode.CIRCADIAN.value})
    assert result[CONF_COLOR_MODE] == ColorTemperatureMode.CIRCADIAN.value


def test_color_mode_defaults_to_circadian() -> None:
    result = _CONTROLLER_YAML_SCHEMA(_base())
    assert result[CONF_COLOR_MODE] == ColorTemperatureMode.CIRCADIAN.value
