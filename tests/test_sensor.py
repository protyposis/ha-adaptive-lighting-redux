from __future__ import annotations

from unittest.mock import MagicMock

from adaptive_lighting_redux.const import WorkaroundType
from adaptive_lighting_redux.managed_light import LightOverrides, ManagedLight
from adaptive_lighting_redux.manual_control import ManualState
from adaptive_lighting_redux.sensor import ALStatusSensor


def _make_sensor(
    *,
    brightness_manual: bool = False,
    color_manual: bool = False,
    sleep: bool = False,
    entity_id: str = "light.test",
) -> ALStatusSensor:
    light = ManagedLight(
        entity_id=entity_id,
        overrides=LightOverrides(),
        workaround=WorkaroundType.NONE,
    )
    light._manual = ManualState(brightness_manual=brightness_manual, color_manual=color_manual)
    light.sleep_mode = sleep

    coordinator = MagicMock()
    coordinator.get_light.return_value = light

    return ALStatusSensor(
        hass=MagicMock(),
        coordinator=coordinator,
        light_entity_id=entity_id,
        subentry_id="sub_1",
    )


def test_native_value_adapting() -> None:
    assert _make_sensor().native_value == "adapting"


def test_native_value_sleep_overrides_manual() -> None:
    s = _make_sensor(brightness_manual=True, color_manual=True, sleep=True)
    assert s.native_value == "sleep"


def test_native_value_manual_both() -> None:
    assert _make_sensor(brightness_manual=True, color_manual=True).native_value == "manual"


def test_native_value_brightness_manual_only() -> None:
    assert _make_sensor(brightness_manual=True).native_value == "manual_brightness_only"


def test_native_value_color_manual_only() -> None:
    assert _make_sensor(color_manual=True).native_value == "manual_color_only"


def test_extra_state_attributes_adapting() -> None:
    attrs = _make_sensor().extra_state_attributes
    assert attrs == {"sleep_mode": False, "brightness_manual": False, "color_manual": False}


def test_extra_state_attributes_sleep() -> None:
    attrs = _make_sensor(sleep=True).extra_state_attributes
    assert attrs["sleep_mode"] is True


def test_extra_state_attributes_manual() -> None:
    attrs = _make_sensor(brightness_manual=True, color_manual=True).extra_state_attributes
    assert attrs["brightness_manual"] is True
    assert attrs["color_manual"] is True


def test_unique_id() -> None:
    assert _make_sensor().unique_id == "sub_1_al_status"
