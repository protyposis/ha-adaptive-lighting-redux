"""YAML schema parity tests - assert that YAML import validates fields identically to the UI flow.

Each test pair (accept + reject) locks in one controller-level field's YAML validator.
See docs/audits/schema-parity.md for the rationale.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import time, timedelta
from typing import cast

import probatio
import pytest

from custom_components.adaptive_lighting_redux import _CONTROLLER_YAML_SCHEMA
from custom_components.adaptive_lighting_redux.const import (
    CONF_AUTO_SLEEP_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_COLOR_MODE,
    CONF_CONTROLLER_NAME,
    CONF_DAYLIGHT_MAX,
    CONF_DAYLIGHT_MIN,
    CONF_EVENING_RAMP_MAX,
    CONF_EVENING_RAMP_MIN,
    CONF_MORNING_RAMP_MAX,
    CONF_MORNING_RAMP_MIN,
    CONF_ROOM_COLOR_NORMALIZATION,
    CONF_SLEEP_TIME,
    CONF_SUNRISE_EVENT,
    CONF_SUNSET_EVENT,
    CONF_TURN_ON_TRANSITION,
    CONF_WAKE_TIME,
    DEFAULT_DAYLIGHT_MAX,
    DEFAULT_DAYLIGHT_MIN,
    DEFAULT_EVENING_RAMP_MAX,
    DEFAULT_EVENING_RAMP_MIN,
    DEFAULT_MORNING_RAMP_MAX,
    DEFAULT_MORNING_RAMP_MIN,
    DEFAULT_ROOM_COLOR_NORMALIZATION,
    DEFAULT_SUNRISE_EVENT,
    DEFAULT_SUNSET_EVENT,
    SunEventId,
)

type ControllerYaml = Mapping[str, object]


def _base() -> dict[str, object]:
    return {CONF_CONTROLLER_NAME: "Test"}


def _validate_controller_yaml(data: dict[str, object]) -> ControllerYaml:
    return cast(ControllerYaml, _CONTROLLER_YAML_SCHEMA(data))


def test_room_color_normalization_defaults() -> None:
    result = _validate_controller_yaml(_base())
    assert result[CONF_ROOM_COLOR_NORMALIZATION] is DEFAULT_ROOM_COLOR_NORMALIZATION


def test_room_color_normalization_accepts_bool() -> None:
    result = _validate_controller_yaml({**_base(), CONF_ROOM_COLOR_NORMALIZATION: True})
    assert result[CONF_ROOM_COLOR_NORMALIZATION] is True


def test_room_color_normalization_rejects_garbage() -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_ROOM_COLOR_NORMALIZATION: "maybe"})


@pytest.mark.parametrize("key", [CONF_SUNRISE_EVENT, CONF_SUNSET_EVENT])
def test_sun_event_accepts_valid_anchor(key: str) -> None:
    result = _validate_controller_yaml({**_base(), key: SunEventId.SUNRISE.value})
    assert result[key] == SunEventId.SUNRISE.value


@pytest.mark.parametrize("key", [CONF_SUNRISE_EVENT, CONF_SUNSET_EVENT])
def test_sun_event_rejects_unknown_anchor(key: str) -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), key: "not-an-anchor"})


def test_sun_event_defaults() -> None:
    result = _validate_controller_yaml(_base())
    assert result[CONF_SUNRISE_EVENT] == DEFAULT_SUNRISE_EVENT.value
    assert result[CONF_SUNSET_EVENT] == DEFAULT_SUNSET_EVENT.value


# ── Daylight Control ──────────────────────────────────────────────────────────


def test_daylight_control_defaults() -> None:
    result = _validate_controller_yaml(_base())
    assert result[CONF_DAYLIGHT_MIN] == DEFAULT_DAYLIGHT_MIN.total_seconds() / 60
    assert result[CONF_DAYLIGHT_MAX] == DEFAULT_DAYLIGHT_MAX.total_seconds() / 60
    assert result[CONF_MORNING_RAMP_MIN] == DEFAULT_MORNING_RAMP_MIN.total_seconds() / 60
    assert result[CONF_MORNING_RAMP_MAX] == DEFAULT_MORNING_RAMP_MAX.total_seconds() / 60
    assert result[CONF_EVENING_RAMP_MIN] == DEFAULT_EVENING_RAMP_MIN.total_seconds() / 60
    assert result[CONF_EVENING_RAMP_MAX] == DEFAULT_EVENING_RAMP_MAX.total_seconds() / 60


def test_daylight_control_accepts_valid_full_config() -> None:
    result = _validate_controller_yaml(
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
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_DAYLIGHT_MAX: timedelta(hours=25)})


def test_morning_ramp_max_exceeds_12h_rejects() -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_MORNING_RAMP_MAX: timedelta(hours=13)})


def test_evening_ramp_max_exceeds_12h_rejects() -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_EVENING_RAMP_MAX: timedelta(hours=13)})


def test_daylight_negative_rejects() -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_DAYLIGHT_MIN: timedelta(hours=-1)})


def test_morning_ramp_negative_rejects() -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_MORNING_RAMP_MIN: timedelta(minutes=-5)})


def test_evening_ramp_negative_rejects() -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_EVENING_RAMP_MIN: timedelta(minutes=-5)})


def test_daylight_max_exactly_24h_accepts() -> None:
    result = _validate_controller_yaml({**_base(), CONF_DAYLIGHT_MAX: timedelta(hours=24)})
    assert result[CONF_DAYLIGHT_MAX] == 1440.0


def test_ramp_max_exactly_12h_accepts() -> None:
    result = _validate_controller_yaml({**_base(), CONF_MORNING_RAMP_MAX: timedelta(hours=12)})
    assert result[CONF_MORNING_RAMP_MAX] == 720.0


def test_color_mode_is_not_accepted_in_yaml() -> None:
    """CONF_COLOR_MODE is intentionally not exposed in YAML (single mode for now)."""
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_COLOR_MODE: "circadian"})


def test_brightness_mode_is_not_accepted_in_yaml() -> None:
    """CONF_BRIGHTNESS_MODE is intentionally not exposed in YAML (single mode for now)."""
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_BRIGHTNESS_MODE: "circadian"})


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        (CONF_WAKE_TIME, "06:15:30", time(6, 15, 30)),
        (CONF_SLEEP_TIME, "22:45:15", time(22, 45, 15)),
    ],
)
def test_sleep_times_accept_hh_mm_ss(key: str, value: str, expected: time) -> None:
    result = _validate_controller_yaml({**_base(), key: value})
    assert result[key] == expected


@pytest.mark.parametrize("key", [CONF_WAKE_TIME, CONF_SLEEP_TIME])
def test_sleep_times_reject_non_string_type(key: str) -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), key: 123})


def test_auto_sleep_mode_accepts_true() -> None:
    result = _validate_controller_yaml({**_base(), CONF_AUTO_SLEEP_MODE: True})
    assert result[CONF_AUTO_SLEEP_MODE] is True


def test_auto_sleep_mode_accepts_false_default() -> None:
    result = _validate_controller_yaml(_base())
    assert result[CONF_AUTO_SLEEP_MODE] is False


def test_auto_sleep_mode_rejects_invalid_value() -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_AUTO_SLEEP_MODE: "not-a-bool"})


# ── Turn-on transition ───────────────────────────────────────────────────────


def test_turn_on_transition_not_present_by_default() -> None:
    result = _validate_controller_yaml(_base())
    assert CONF_TURN_ON_TRANSITION not in result


def test_turn_on_transition_accepts_zero() -> None:
    result = _validate_controller_yaml({**_base(), CONF_TURN_ON_TRANSITION: 0})
    assert result[CONF_TURN_ON_TRANSITION] == 0


def test_turn_on_transition_accepts_fifty() -> None:
    result = _validate_controller_yaml({**_base(), CONF_TURN_ON_TRANSITION: 50})
    assert result[CONF_TURN_ON_TRANSITION] == 50


def test_turn_on_transition_accepts_max() -> None:
    result = _validate_controller_yaml({**_base(), CONF_TURN_ON_TRANSITION: 100})
    assert result[CONF_TURN_ON_TRANSITION] == 100


def test_turn_on_transition_accepts_float() -> None:
    result = _validate_controller_yaml({**_base(), CONF_TURN_ON_TRANSITION: 0.5})
    assert result[CONF_TURN_ON_TRANSITION] == 0.5


def test_turn_on_transition_rejects_negative() -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_TURN_ON_TRANSITION: -1})


def test_turn_on_transition_rejects_above_max() -> None:
    with pytest.raises(probatio.Invalid):
        _CONTROLLER_YAML_SCHEMA({**_base(), CONF_TURN_ON_TRANSITION: 101})
