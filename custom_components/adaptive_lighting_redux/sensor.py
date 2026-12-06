from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    CONF_LIGHT_ENTITY_ID,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    SUBENTRY_TYPE_CONTROLLER,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    WorkaroundType,
)
from .controller import (
    ADAPTATION_BRIGHTNESS_SENSOR_SUFFIX,
    ADAPTATION_COLOR_TEMP_SENSOR_SUFFIX,
    Controller,
)
from .device_helpers import bind_to_light_device, controller_device_info
from .dispatcher import (
    AdaptiveValuesUpdated,
    ConfigUpdated,
    ControllerConfigUpdated,
    ControllerEnabledChanged,
    ControllerSuspensionChanged,
    LightStateChanged,
    ManualStateChanged,
    SleepModeChanged,
)
from .managed_light import LightOverrides
from .sun_tracker import AdaptiveValues
from .switch import is_adaptation_enabled

if TYPE_CHECKING:
    from . import AdaptiveLightingConfigEntry

PARALLEL_UPDATES = 0

_DESCRIPTION = SensorEntityDescription(
    key="al_status",
    translation_key="status",
    entity_category=EntityCategory.DIAGNOSTIC,
    device_class=SensorDeviceClass.ENUM,
    options=[
        "adapting_all",
        "adapting_brightness",
        "adapting_color",
        "paused",
        "idle",
        "disabled",
        "unsupported",
        "suspended",
    ],
)


_NONE_SENTINEL = "none"


def _control_mode_label(workaround: WorkaroundType) -> str:
    return "standard" if workaround == WorkaroundType.NONE else workaround.value


def _active_overrides(overrides: LightOverrides) -> dict[str, object] | str:
    result: dict[str, object] = {}
    if overrides.min_brightness is not None:
        result["min_brightness"] = overrides.min_brightness
    if overrides.max_brightness is not None:
        result["max_brightness"] = overrides.max_brightness
    if overrides.min_color_temp is not None:
        result["min_color_temp"] = overrides.min_color_temp
    if overrides.max_color_temp is not None:
        result["max_color_temp"] = overrides.max_color_temp
    if overrides.adapt_mode is not None:
        result["adapt_mode"] = (
            overrides.adapt_mode.value if isinstance(overrides.adapt_mode, AdaptMode) else str(overrides.adapt_mode)
        )
    return result if result else _NONE_SENTINEL


def _build_adjustments(
    *,
    sleep_mode: bool,
    sleep_brightness_pct: int,
    sleep_color_temp_kelvin: int,
    room_clamp: tuple[int, int] | None,
    adapt_mode: AdaptMode,
    supports_brightness: bool,
    supports_color_temp: bool,
    brightness_manual: bool,
    color_manual: bool,
) -> list[dict[str, object]] | str:
    steps: list[dict[str, object]] = []
    if sleep_mode:
        steps.append(
            {
                "step": "sleep_mode",
                "brightness_pct": sleep_brightness_pct,
                "color_temp_kelvin": sleep_color_temp_kelvin,
            }
        )
    if room_clamp is not None:
        steps.append(
            {
                "step": "room_color_clamp",
                "min_kelvin": room_clamp[0],
                "max_kelvin": room_clamp[1],
            }
        )
    if adapt_mode == AdaptMode.ADAPT_NONE:
        if supports_brightness:
            steps.append({"step": "brightness_suppressed", "reason": "adapt_mode_none"})
        if supports_color_temp:
            steps.append({"step": "color_suppressed", "reason": "adapt_mode_none"})
    elif adapt_mode == AdaptMode.ADAPT_PARTIAL:
        if supports_brightness and brightness_manual:
            steps.append({"step": "brightness_suppressed", "reason": "manual_control"})
        if supports_color_temp and color_manual:
            steps.append({"step": "color_suppressed", "reason": "manual_control"})
    return steps if steps else _NONE_SENTINEL


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdaptiveLightingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    controller = entry.runtime_data
    controller_subentry = next(
        (s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_TYPE_CONTROLLER), None
    )
    controller_subentry_id = controller_subentry.subentry_id if controller_subentry else None

    async_add_entities(
        [
            AdaptationBrightnessSensor(controller=controller, entry=entry),
            AdaptationColorTempSensor(controller=controller, entry=entry),
        ],
        config_subentry_id=controller_subentry_id,
    )

    def _add_for_subentry(subentry: ConfigSubentry) -> None:
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        if entity_id:
            async_add_entities(
                [
                    StatusSensor(
                        hass=hass,
                        controller=controller,
                        light_entity_id=entity_id,
                        entry_id=entry.entry_id,
                        subentry_id=subentry.subentry_id,
                    )
                ],
                config_subentry_id=subentry.subentry_id,
            )

    controller.register_new_subentry_handler(_add_for_subentry)

    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            continue
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        if not entity_id:
            continue
        async_add_entities(
            [
                StatusSensor(
                    hass=hass,
                    controller=controller,
                    light_entity_id=entity_id,
                    entry_id=entry.entry_id,
                    subentry_id=subentry.subentry_id,
                )
            ],
            config_subentry_id=subentry.subentry_id,
        )


class StatusSensor(SensorEntity):
    entity_description = _DESCRIPTION
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        *,
        hass: HomeAssistant,
        controller: Controller,
        light_entity_id: str,
        entry_id: str,
        subentry_id: str,
    ) -> None:
        self._hass = hass
        self._controller = controller
        self._light_entity_id = light_entity_id
        self._entry_id = entry_id
        self._subentry_id = subentry_id
        self._attr_unique_id = f"{subentry_id}_{_DESCRIPTION.key}"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(bind_to_light_device(self._hass, self.entity_id, self._light_entity_id))

        dispatcher = self._controller.dispatcher
        self.async_on_remove(dispatcher.subscribe(SleepModeChanged, self._on_sleep_mode_changed))
        self.async_on_remove(dispatcher.subscribe(ConfigUpdated, self._on_config_updated))
        self.async_on_remove(dispatcher.subscribe(ControllerConfigUpdated, self._on_controller_config_updated))
        self.async_on_remove(dispatcher.subscribe(LightStateChanged, self._on_light_state_changed))
        self.async_on_remove(dispatcher.subscribe(ManualStateChanged, self._on_manual_state_changed))
        self.async_on_remove(dispatcher.subscribe(ControllerEnabledChanged, self._on_controller_enabled_changed))
        self.async_on_remove(dispatcher.subscribe(ControllerSuspensionChanged, self._on_controller_suspension_changed))

    def _on_sleep_mode_changed(self, event: SleepModeChanged) -> None:
        if event.entity_id == self._light_entity_id:
            self.async_write_ha_state()

    def _on_config_updated(self, event: ConfigUpdated) -> None:
        if event.entity_id == self._light_entity_id:
            self.async_write_ha_state()

    def _on_controller_config_updated(self, _event: ControllerConfigUpdated) -> None:
        self.async_write_ha_state()

    def _on_light_state_changed(self, event: LightStateChanged) -> None:
        if event.entity_id == self._light_entity_id:
            self.async_write_ha_state()

    def _on_manual_state_changed(self, event: ManualStateChanged) -> None:
        if event.entity_id == self._light_entity_id:
            self.async_write_ha_state()

    def _on_controller_enabled_changed(self, _event: ControllerEnabledChanged) -> None:
        self.async_write_ha_state()

    def _on_controller_suspension_changed(self, _event: ControllerSuspensionChanged) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        light = self._controller.get_light(self._light_entity_id)
        return super().available and light is not None and light.is_available

    @property
    def native_value(self) -> str:
        # State semantics: `adapting_*` means the adaptation engine is in control of the
        # light, regardless of whether it is targeting the daytime curve or sleep-mode
        # values. Sleep mode is intentionally NOT a separate state — it changes WHAT the
        # engine targets, not WHETHER the engine is in control. The opposite of
        # `adapting_*` is `paused` (user has taken manual control), not "sleeping".
        # Sleep-mode status is exposed via the `sleep_mode` attribute and the `adjustments`
        # attribute for users who need to distinguish the two adaptation regimes.
        if self._controller.is_suspended:
            return "suspended"
        if not is_adaptation_enabled(self._hass, self._entry_id, self._subentry_id):
            return "disabled"
        light = self._controller.get_light(self._light_entity_id)
        if light is None or not light.is_on:
            return "idle"
        caps = light.capabilities
        if caps is not None and caps.is_onoff_only:
            return "unsupported"
        adapts_brightness = caps is None or caps.supports_brightness
        adapts_color = caps is None or caps.supports_color_temp
        if light.manual.all_manual:
            return "paused"
        adapting_brightness = adapts_brightness and not light.manual.brightness_manual
        adapting_color = adapts_color and not light.manual.color_manual
        if adapting_brightness and adapting_color:
            return "adapting_all"
        if adapting_brightness:
            return "adapting_brightness"
        if adapting_color:
            return "adapting_color"
        return "paused"

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        light = self._controller.get_light(self._light_entity_id)
        if light is None:
            return {"sleep_mode": False, "brightness_manual": False, "color_manual": False}
        attrs: dict[str, object] = {
            "sleep_mode": light.sleep_mode,
            "brightness_manual": light.manual.brightness_manual,
            "color_manual": light.manual.color_manual,
            "control_mode": _control_mode_label(light.workaround),
            "control_mode_resolved": _control_mode_label(
                self._controller.light_controller.get_workaround_type(self._light_entity_id)
            ),
            "overrides": _active_overrides(light.overrides),
        }
        adaptive = light.last_adaptive_values
        if adaptive is not None:
            attrs["adaptive_brightness_pct"] = adaptive.brightness_pct
            attrs["adaptive_color_temp_kelvin"] = adaptive.color_temp_kelvin
        caps = light.capabilities
        options = self._controller.entry.options
        attrs["adjustments"] = _build_adjustments(
            sleep_mode=light.sleep_mode,
            sleep_brightness_pct=int(options.get(CONF_SLEEP_BRIGHTNESS, DEFAULT_SLEEP_BRIGHTNESS)),
            sleep_color_temp_kelvin=int(options.get(CONF_SLEEP_COLOR_TEMP, DEFAULT_SLEEP_COLOR_TEMP)),
            room_clamp=light.last_room_clamp,
            adapt_mode=self._controller.get_adapt_mode(self._light_entity_id),
            supports_brightness=caps is None or caps.supports_brightness,
            supports_color_temp=caps is None or caps.supports_color_temp,
            brightness_manual=light.manual.brightness_manual,
            color_manual=light.manual.color_manual,
        )
        applied = light.last_applied_attrs
        if applied:
            applied_brightness = applied.get("brightness")
            if applied_brightness is not None:
                attrs["applied_brightness"] = applied_brightness
            applied_kelvin = applied.get("color_temp_kelvin")
            if applied_kelvin is not None:
                attrs["applied_color_temp_kelvin"] = applied_kelvin
            applied_rgb = applied.get("rgb_color")
            if applied_rgb is not None:
                attrs["applied_rgb_color"] = applied_rgb
        state = self._hass.states.get(self._light_entity_id)
        if state is not None:
            for key in ("brightness", "color_temp_kelvin", "hs_color", "rgb_color", "xy_color"):
                value = state.attributes.get(key)
                if value is not None:
                    attrs[f"current_{key}"] = value
        return attrs


_ADAPTATION_BRIGHTNESS_DESCRIPTION = SensorEntityDescription(
    key=ADAPTATION_BRIGHTNESS_SENSOR_SUFFIX,
    translation_key=ADAPTATION_BRIGHTNESS_SENSOR_SUFFIX,
    entity_category=EntityCategory.DIAGNOSTIC,
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement=PERCENTAGE,
    entity_registry_enabled_default=False,
)

_ADAPTATION_COLOR_TEMP_DESCRIPTION = SensorEntityDescription(
    key=ADAPTATION_COLOR_TEMP_SENSOR_SUFFIX,
    translation_key=ADAPTATION_COLOR_TEMP_SENSOR_SUFFIX,
    entity_category=EntityCategory.DIAGNOSTIC,
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement=UnitOfTemperature.KELVIN,
    entity_registry_enabled_default=False,
)


class _AdaptationSensorBase(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, *, controller: Controller, entry: AdaptiveLightingConfigEntry, suffix: str) -> None:
        self._controller = controller
        self._attr_unique_id = f"{entry.entry_id}_{suffix}"
        self._attr_device_info = controller_device_info(entry.entry_id, entry.title)
        self._value: int | None = None

    async def async_added_to_hass(self) -> None:
        dispatcher = self._controller.dispatcher
        self.async_on_remove(dispatcher.subscribe(AdaptiveValuesUpdated, self._on_adaptive_values_updated))
        self.async_on_remove(dispatcher.subscribe(ControllerSuspensionChanged, self._on_suspension_changed))

    @property
    def available(self) -> bool:
        return super().available and not self._controller.is_suspended

    def _on_suspension_changed(self, event: ControllerSuspensionChanged) -> None:
        if event.suspended:
            self._value = None
        self.async_write_ha_state()

    def _on_adaptive_values_updated(self, event: AdaptiveValuesUpdated) -> None:
        new_value = self._read(event.adaptive_values)
        if new_value == self._value:
            return
        self._value = new_value
        self.async_write_ha_state()

    def _read(self, adaptive: AdaptiveValues) -> int:
        raise NotImplementedError

    @property
    def native_value(self) -> int | None:
        return self._value


class AdaptationBrightnessSensor(_AdaptationSensorBase):
    entity_description = _ADAPTATION_BRIGHTNESS_DESCRIPTION

    def __init__(self, *, controller: Controller, entry: AdaptiveLightingConfigEntry) -> None:
        super().__init__(controller=controller, entry=entry, suffix=ADAPTATION_BRIGHTNESS_SENSOR_SUFFIX)

    def _read(self, adaptive: AdaptiveValues) -> int:
        return adaptive.brightness_pct


class AdaptationColorTempSensor(_AdaptationSensorBase):
    entity_description = _ADAPTATION_COLOR_TEMP_DESCRIPTION

    def __init__(self, *, controller: Controller, entry: AdaptiveLightingConfigEntry) -> None:
        super().__init__(controller=controller, entry=entry, suffix=ADAPTATION_COLOR_TEMP_SENSOR_SUFFIX)

    def _read(self, adaptive: AdaptiveValues) -> int:
        return adaptive.color_temp_kelvin
