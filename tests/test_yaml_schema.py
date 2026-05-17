"""YAML schema parity tests - assert that YAML import validates fields identically to the UI flow.

Each test pair (accept + reject) locks in one controller-level field's YAML validator.
See docs/audits/schema-parity.md for the rationale.
"""

from __future__ import annotations

from datetime import time

import pytest
import voluptuous as vol

from custom_components.adaptive_lighting_redux import _CONTROLLER_YAML_SCHEMA
from custom_components.adaptive_lighting_redux.const import (
    CONF_CONTROLLER_NAME,
    CONF_EARLIEST_SUNRISE,
    CONF_EARLIEST_SUNSET,
    CONF_LATEST_SUNRISE,
    CONF_LATEST_SUNSET,
    CONF_ROOM_COLOR_NORMALIZATION,
    CONF_SUNRISE_EVENT,
    CONF_SUNSET_EVENT,
    DEFAULT_ROOM_COLOR_NORMALIZATION,
    DEFAULT_SUNRISE_EVENT,
    DEFAULT_SUNSET_EVENT,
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
