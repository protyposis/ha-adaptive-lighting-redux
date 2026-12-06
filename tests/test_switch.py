from __future__ import annotations

from unittest.mock import MagicMock

from custom_components.adaptive_lighting_redux.const import DOMAIN
from custom_components.adaptive_lighting_redux.switch import (
    _CONTROLLER_ENABLED_KEY,
    _LIGHT_ENABLED_KEY,
    is_adaptation_enabled,
    is_controller_enabled,
    is_light_enabled,
)


def _hass(data: dict | None = None) -> MagicMock:
    hass = MagicMock()
    hass.data = {DOMAIN: data or {}}
    return hass


def test_controller_enabled_default() -> None:
    assert is_controller_enabled(_hass(), "entry_1") is True


def test_controller_disabled() -> None:
    hass = _hass({_CONTROLLER_ENABLED_KEY: {"entry_1": False}})
    assert is_controller_enabled(hass, "entry_1") is False


def test_light_enabled_default() -> None:
    assert is_light_enabled(_hass(), "sub_1") is True


def test_light_disabled() -> None:
    hass = _hass({_LIGHT_ENABLED_KEY: {"sub_1": False}})
    assert is_light_enabled(hass, "sub_1") is False


def test_adaptation_enabled_all_on() -> None:
    assert is_adaptation_enabled(_hass(), "entry_1", "sub_1") is True


def test_adaptation_disabled_controller() -> None:
    hass = _hass({_CONTROLLER_ENABLED_KEY: {"entry_1": False}})
    assert is_adaptation_enabled(hass, "entry_1", "sub_1") is False


def test_adaptation_disabled_light() -> None:
    hass = _hass({_LIGHT_ENABLED_KEY: {"sub_1": False}})
    assert is_adaptation_enabled(hass, "entry_1", "sub_1") is False


def test_adaptation_enabled_ignores_other_controller() -> None:
    hass = _hass({_CONTROLLER_ENABLED_KEY: {"entry_2": False}})
    assert is_adaptation_enabled(hass, "entry_1", "sub_1") is True


def test_adaptation_enabled_ignores_other_light() -> None:
    hass = _hass({_LIGHT_ENABLED_KEY: {"sub_2": False}})
    assert is_adaptation_enabled(hass, "entry_1", "sub_1") is True
