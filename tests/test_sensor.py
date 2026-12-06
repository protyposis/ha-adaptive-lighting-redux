from __future__ import annotations

from unittest.mock import MagicMock

from custom_components.adaptive_lighting_redux.capability_checker import CM_BRIGHTNESS, CM_COLOR_TEMP, LightCapabilities
from custom_components.adaptive_lighting_redux.const import DOMAIN, AdaptMode, WorkaroundType
from custom_components.adaptive_lighting_redux.dispatcher import (
    ConfigUpdated,
    ControllerConfigUpdated,
    ControllerSuspensionChanged,
    LightStateChanged,
    SleepModeChanged,
)
from custom_components.adaptive_lighting_redux.managed_light import LightOverrides, ManagedLight
from custom_components.adaptive_lighting_redux.manual_control import ManualState
from custom_components.adaptive_lighting_redux.sensor import StatusSensor
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues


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
    overrides: LightOverrides | None = None,
    last_adaptive_values: AdaptiveValues | None = None,
    last_room_clamp: tuple[int, int] | None = None,
    last_applied_attrs: dict[str, object] | None = None,
    suspended: bool = False,
    options: dict[str, object] | None = None,
    adapt_mode: AdaptMode = AdaptMode.ADAPT_PARTIAL,
) -> StatusSensor:
    light = ManagedLight(
        entity_id=entity_id,
        overrides=overrides if overrides is not None else LightOverrides(),
        workaround=WorkaroundType.NONE,
    )
    light._manual = ManualState(brightness_manual=brightness_manual, color_manual=color_manual)
    light.sleep_mode = sleep
    light.is_on = is_on
    if supported_color_modes is not None:
        light._capabilities = LightCapabilities(entity_id=entity_id, supported_color_modes=supported_color_modes)
    if last_adaptive_values is not None or last_room_clamp is not None:
        light.record_compute_inputs(
            last_adaptive_values
            if last_adaptive_values is not None
            else AdaptiveValues(brightness_pct=100, color_temp_kelvin=6500, sun_position=1.0),
            last_room_clamp,
        )
    if last_applied_attrs is not None:
        light.record_applied(last_applied_attrs)

    controller = MagicMock()
    controller.get_light.return_value = light
    controller.light_controller.get_workaround_type.return_value = WorkaroundType.NONE
    controller.get_adapt_mode.return_value = adapt_mode
    controller.is_suspended = suspended
    controller.entry.options = options or {}
    hass = MagicMock()
    hass.states.get.return_value = None
    hass.data = {
        DOMAIN: {
            "controller_enabled": {"entry_1": controller_enabled},
            "light_enabled": {"sub_1": light_enabled},
        }
    }

    return StatusSensor(
        hass=hass,
        controller=controller,
        light_entity_id=entity_id,
        entry_id="entry_1",
        subentry_id="sub_1",
    )


def test_native_value_adapting() -> None:
    assert _make_sensor().native_value == "adapting_all"


def test_native_value_suspended_before_disabled() -> None:
    sensor = _make_sensor(suspended=True, controller_enabled=False)
    assert sensor.native_value == "suspended"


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


def test_native_value_suspended_when_controller_suspended() -> None:
    sensor = _make_sensor(suspended=True)
    assert sensor.native_value == "suspended"


def test_extra_state_attributes_adapting() -> None:
    attrs = _make_sensor().extra_state_attributes
    assert attrs == {
        "sleep_mode": False,
        "brightness_manual": False,
        "color_manual": False,
        "control_mode": "standard",
        "control_mode_resolved": "standard",
        "overrides": "none",
        "adjustments": "none",
    }


def test_extra_state_attributes_exposes_adaptive_values() -> None:
    attrs = _make_sensor(
        last_adaptive_values=AdaptiveValues(brightness_pct=42, color_temp_kelvin=3200, sun_position=-0.3),
    ).extra_state_attributes
    assert attrs["adaptive_brightness_pct"] == 42
    assert attrs["adaptive_color_temp_kelvin"] == 3200


def test_adjustments_lists_room_color_clamp() -> None:
    attrs = _make_sensor(last_room_clamp=(2700, 4000)).extra_state_attributes
    assert attrs["adjustments"] == [
        {"step": "room_color_clamp", "min_kelvin": 2700, "max_kelvin": 4000},
    ]


def test_adjustments_empty_when_no_post_processing() -> None:
    attrs = _make_sensor().extra_state_attributes
    assert attrs["adjustments"] == "none"


def test_overrides_none_when_no_overrides() -> None:
    attrs = _make_sensor().extra_state_attributes
    assert attrs["overrides"] == "none"


def test_adjustments_lists_sleep_mode_with_configured_values() -> None:
    sensor = _make_sensor(sleep=True, options={"sleep_brightness": 5, "sleep_color_temp": 1500})
    attrs = sensor.extra_state_attributes
    assert attrs["adjustments"] == [
        {"step": "sleep_mode", "brightness_pct": 5, "color_temp_kelvin": 1500},
    ]


def test_adjustments_sleep_then_room_clamp_in_order() -> None:
    attrs = _make_sensor(sleep=True, last_room_clamp=(2200, 3500)).extra_state_attributes
    assert attrs["adjustments"] == [
        {"step": "sleep_mode", "brightness_pct": 1, "color_temp_kelvin": 1000},
        {"step": "room_color_clamp", "min_kelvin": 2200, "max_kelvin": 3500},
    ]


def test_adjustments_manual_brightness_suppression() -> None:
    attrs = _make_sensor(brightness_manual=True).extra_state_attributes
    assert attrs["adjustments"] == [{"step": "brightness_suppressed", "reason": "manual_control"}]


def test_adjustments_manual_color_suppression() -> None:
    attrs = _make_sensor(color_manual=True).extra_state_attributes
    assert attrs["adjustments"] == [{"step": "color_suppressed", "reason": "manual_control"}]


def test_adjustments_adapt_none_suppresses_both() -> None:
    attrs = _make_sensor(adapt_mode=AdaptMode.ADAPT_NONE).extra_state_attributes
    assert attrs["adjustments"] == [
        {"step": "brightness_suppressed", "reason": "adapt_mode_none"},
        {"step": "color_suppressed", "reason": "adapt_mode_none"},
    ]


def test_adjustments_adapt_all_ignores_manual_flags() -> None:
    sensor = _make_sensor(brightness_manual=True, color_manual=True, adapt_mode=AdaptMode.ADAPT_ALL)
    attrs = sensor.extra_state_attributes
    assert attrs["adjustments"] == "none"


def test_extra_state_attributes_exposes_applied_values() -> None:
    attrs = _make_sensor(
        last_applied_attrs={"brightness": 128, "color_temp_kelvin": 3000, "rgb_color": (255, 180, 100)},
    ).extra_state_attributes
    assert attrs["applied_brightness"] == 128
    assert attrs["applied_color_temp_kelvin"] == 3000
    assert attrs["applied_rgb_color"] == (255, 180, 100)


def test_extra_state_attributes_exposes_active_overrides() -> None:
    attrs = _make_sensor(
        overrides=LightOverrides(min_brightness=10, max_color_temp=4500, adapt_mode=AdaptMode.ADAPT_ALL),
    ).extra_state_attributes
    assert attrs["overrides"] == {
        "min_brightness": 10,
        "max_color_temp": 4500,
        "adapt_mode": AdaptMode.ADAPT_ALL.value,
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


def _stub_write_state(entity: object) -> MagicMock:
    write_state = MagicMock()
    object.__setattr__(entity, "async_write_ha_state", write_state)
    return write_state


def test_on_sleep_mode_changed_writes_state_for_own_light() -> None:
    sensor = _make_sensor()
    write_state = _stub_write_state(sensor)

    sensor._on_sleep_mode_changed(SleepModeChanged(entity_id="light.test", enabled=True))
    write_state.assert_called_once_with()


def test_on_sleep_mode_changed_ignores_other_light() -> None:
    sensor = _make_sensor()
    write_state = _stub_write_state(sensor)

    sensor._on_sleep_mode_changed(SleepModeChanged(entity_id="light.other", enabled=True))
    write_state.assert_not_called()


def test_on_config_updated_writes_state_for_own_light() -> None:
    sensor = _make_sensor()
    write_state = _stub_write_state(sensor)

    sensor._on_config_updated(ConfigUpdated(entity_id="light.test"))
    write_state.assert_called_once_with()


def test_on_config_updated_ignores_other_light() -> None:
    sensor = _make_sensor()
    write_state = _stub_write_state(sensor)

    sensor._on_config_updated(ConfigUpdated(entity_id="light.other"))
    write_state.assert_not_called()


def test_on_controller_config_updated_always_writes_state() -> None:
    sensor = _make_sensor()
    write_state = _stub_write_state(sensor)

    sensor._on_controller_config_updated(ControllerConfigUpdated())
    write_state.assert_called_once_with()


def test_on_controller_suspension_changed_writes_state() -> None:
    sensor = _make_sensor()
    write_state = _stub_write_state(sensor)

    sensor._on_controller_suspension_changed(ControllerSuspensionChanged(entity_id="entry_1", suspended=True))
    write_state.assert_called_once_with()


def test_on_light_state_changed_writes_state_for_own_light() -> None:
    sensor = _make_sensor()
    write_state = _stub_write_state(sensor)

    sensor._on_light_state_changed(LightStateChanged(entity_id="light.test"))
    write_state.assert_called_once_with()


def test_on_light_state_changed_ignores_other_light() -> None:
    sensor = _make_sensor()
    write_state = _stub_write_state(sensor)

    sensor._on_light_state_changed(LightStateChanged(entity_id="light.other"))
    write_state.assert_not_called()
