# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingTypeArgument=false, reportUntypedFunctionDecorator=false, reportUnusedCallResult=false, reportPrivateUsage=false
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from custom_components.adaptive_lighting_redux.device_helpers import (
    _try_bind,
    bind_to_light_device,
    controller_device_info,
)


def test_controller_device_info_contains_correct_fields() -> None:
    info = controller_device_info("entry-1", "Living Room")

    assert ("adaptive_lighting_redux", "entry-1") in info.get("identifiers", set())
    assert info.get("name") == "Living Room Light Adaptation Controller"
    assert info.get("manufacturer") == "Adaptive Lighting Redux"
    assert info.get("model") == "Adaptive Lighting Controller"


def test_try_bind_returns_false_when_light_not_in_registry() -> None:
    hass = MagicMock()
    entity_reg = MagicMock()
    entity_reg.async_get = MagicMock(return_value=None)

    with patch(
        "custom_components.adaptive_lighting_redux.device_helpers.er.async_get",
        return_value=entity_reg,
    ):
        result = _try_bind(hass, "switch.alx_test", "light.test")

    assert result is False
    entity_reg.async_update_entity.assert_not_called()


def test_try_bind_returns_false_when_light_has_no_device_id() -> None:
    hass = MagicMock()
    entity_reg = MagicMock()
    entity_reg.async_get = MagicMock(return_value=SimpleNamespace(device_id=None))

    with patch(
        "custom_components.adaptive_lighting_redux.device_helpers.er.async_get",
        return_value=entity_reg,
    ):
        result = _try_bind(hass, "switch.alx_test", "light.test")

    assert result is False
    entity_reg.async_update_entity.assert_not_called()


def test_try_bind_returns_true_and_updates_entity_when_device_found() -> None:
    hass = MagicMock()
    entity_reg = MagicMock()
    entity_reg.async_get = MagicMock(return_value=SimpleNamespace(device_id="dev-99"))

    with patch(
        "custom_components.adaptive_lighting_redux.device_helpers.er.async_get",
        return_value=entity_reg,
    ):
        result = _try_bind(hass, "switch.alx_test", "light.test")

    assert result is True
    entity_reg.async_update_entity.assert_called_once_with("switch.alx_test", device_id="dev-99")


def test_bind_to_light_device_skips_listener_when_bind_succeeds() -> None:
    hass = MagicMock()

    with (
        patch(
            "custom_components.adaptive_lighting_redux.device_helpers._try_bind",
            return_value=True,
        ),
        patch("custom_components.adaptive_lighting_redux.device_helpers.async_track_state_change_event") as mock_track,
    ):
        bind_to_light_device(hass, "switch.alx_test", "light.test")

    mock_track.assert_not_called()


def test_bind_to_light_device_registers_listener_when_bind_fails() -> None:
    hass = MagicMock()

    with (
        patch(
            "custom_components.adaptive_lighting_redux.device_helpers._try_bind",
            return_value=False,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.device_helpers.async_track_state_change_event",
            return_value=MagicMock(),
        ) as mock_track,
    ):
        bind_to_light_device(hass, "switch.alx_test", "light.test")

    mock_track.assert_called_once()
