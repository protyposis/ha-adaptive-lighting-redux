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
