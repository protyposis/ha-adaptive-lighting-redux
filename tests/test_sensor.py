from __future__ import annotations

from unittest.mock import MagicMock

from adaptive_lighting_redux.capability_checker import CM_BRIGHTNESS, CM_COLOR_TEMP, LightCapabilities
from adaptive_lighting_redux.const import DOMAIN, WorkaroundType
from adaptive_lighting_redux.dispatcher import (
    ConfigUpdated,
    ControllerConfigUpdated,
    LightStateChanged,
    SleepModeChanged,
)
from adaptive_lighting_redux.managed_light import LightOverrides, ManagedLight
from adaptive_lighting_redux.manual_control import ManualState
from adaptive_lighting_redux.sensor import ALStatusSensor


def _make_sensor(
    *,
    brightness_manual: bool = False,
    color_manual: bool = False,
    sleep: bool = False,
    is_on: bool = True,
    controller_enabled: bool = True,
    light_enabled: bool = True,
    supported_color_modes: frozenset[str] | None = None,
    entity_id: str = "light.test",
) -> ALStatusSensor:
    light = ManagedLight(
        entity_id=entity_id,
        overrides=LightOverrides(),
        workaround=WorkaroundType.NONE,
    )
    light._manual = ManualState(brightness_manual=brightness_manual, color_manual=color_manual)
    light.sleep_mode = sleep
    light.is_on = is_on
    if supported_color_modes is not None:
        light._capabilities = LightCapabilities(entity_id=entity_id, supported_color_modes=supported_color_modes)

    controller = MagicMock()
    controller.get_light.return_value = light
    controller.light_controller.get_workaround_type.return_value = WorkaroundType.NONE
    hass = MagicMock()
    hass.states.get.return_value = None
    hass.data = {
        DOMAIN: {
            "controller_enabled": {"entry_1": controller_enabled},
            "light_enabled": {"sub_1": light_enabled},
        }
    }

    return ALStatusSensor(
        hass=hass,
        controller=controller,
        light_entity_id=entity_id,
        entry_id="entry_1",
        subentry_id="sub_1",
    )


def test_native_value_adapting() -> None:
    assert _make_sensor().native_value == "adapting_all"


def test_native_value_sleep_does_not_change_status() -> None:
    s = _make_sensor(brightness_manual=True, color_manual=True, sleep=True)
    assert s.native_value == "paused"


def test_native_value_manual_both() -> None:
    assert _make_sensor(brightness_manual=True, color_manual=True).native_value == "paused"


def test_native_value_brightness_manual_only() -> None:
    assert _make_sensor(brightness_manual=True).native_value == "adapting_color"


def test_native_value_brightness_manual_only_without_color_support_pauses() -> None:
    assert (
        _make_sensor(brightness_manual=True, supported_color_modes=frozenset({CM_BRIGHTNESS})).native_value == "paused"
    )


def test_native_value_color_manual_only() -> None:
    assert _make_sensor(color_manual=True).native_value == "adapting_brightness"


def test_native_value_color_temp_light_can_adapt_color() -> None:
    assert (
        _make_sensor(brightness_manual=True, supported_color_modes=frozenset({CM_COLOR_TEMP})).native_value
        == "adapting_color"
    )


def test_native_value_idle_when_light_off() -> None:
    assert _make_sensor(is_on=False).native_value == "idle"


def test_native_value_disabled_when_controller_off() -> None:
    assert _make_sensor(controller_enabled=False).native_value == "disabled"


def test_native_value_disabled_when_light_off() -> None:
    assert _make_sensor(light_enabled=False).native_value == "disabled"


def test_extra_state_attributes_adapting() -> None:
    attrs = _make_sensor().extra_state_attributes
    assert attrs == {
        "sleep_mode": False,
        "brightness_manual": False,
        "color_manual": False,
        "control_mode": "standard",
        "control_mode_resolved": "standard",
    }


def test_extra_state_attributes_sleep() -> None:
    attrs = _make_sensor(sleep=True).extra_state_attributes
    assert attrs["sleep_mode"] is True


def test_extra_state_attributes_manual() -> None:
    attrs = _make_sensor(brightness_manual=True, color_manual=True).extra_state_attributes
    assert attrs["brightness_manual"] is True
    assert attrs["color_manual"] is True


def test_unique_id() -> None:
    assert _make_sensor().unique_id == "sub_1_al_status"


def test_on_sleep_mode_changed_writes_state_for_own_light() -> None:
    sensor = _make_sensor()
    sensor.async_write_ha_state = MagicMock()

    sensor._on_sleep_mode_changed(SleepModeChanged(entity_id="light.test", enabled=True))
    sensor.async_write_ha_state.assert_called_once_with()


def test_on_sleep_mode_changed_ignores_other_light() -> None:
    sensor = _make_sensor()
    sensor.async_write_ha_state = MagicMock()

    sensor._on_sleep_mode_changed(SleepModeChanged(entity_id="light.other", enabled=True))
    sensor.async_write_ha_state.assert_not_called()


def test_on_config_updated_writes_state_for_own_light() -> None:
    sensor = _make_sensor()
    sensor.async_write_ha_state = MagicMock()

    sensor._on_config_updated(ConfigUpdated(entity_id="light.test"))
    sensor.async_write_ha_state.assert_called_once_with()


def test_on_config_updated_ignores_other_light() -> None:
    sensor = _make_sensor()
    sensor.async_write_ha_state = MagicMock()

    sensor._on_config_updated(ConfigUpdated(entity_id="light.other"))
    sensor.async_write_ha_state.assert_not_called()


def test_on_controller_config_updated_always_writes_state() -> None:
    sensor = _make_sensor()
    sensor.async_write_ha_state = MagicMock()

    sensor._on_controller_config_updated(ControllerConfigUpdated())
    sensor.async_write_ha_state.assert_called_once_with()


def test_on_light_state_changed_writes_state_for_own_light() -> None:
    sensor = _make_sensor()
    sensor.async_write_ha_state = MagicMock()

    sensor._on_light_state_changed(
        LightStateChanged(entity_id="light.test", new_state="on", old_state="off", attributes={})
    )
    sensor.async_write_ha_state.assert_called_once_with()


def test_on_light_state_changed_ignores_other_light() -> None:
    sensor = _make_sensor()
    sensor.async_write_ha_state = MagicMock()

    sensor._on_light_state_changed(
        LightStateChanged(entity_id="light.other", new_state="on", old_state="off", attributes={})
    )
    sensor.async_write_ha_state.assert_not_called()
