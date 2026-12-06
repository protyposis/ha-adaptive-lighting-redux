from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import cast

import probatio
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
    ATTR_TRANSITION,
    LightEntity,
)
from homeassistant.components.light.const import ColorMode, LightEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN

CONF_SIMULATED_LIGHTS = "simulated_lights"
CONF_SIMULATED_DEVICES = "simulated_devices"

type SimulatedConfigEntry = ConfigEntry[None]

_DEVICE_SCHEMA = probatio.Schema(
    {
        probatio.Required("name"): cv.string,
        probatio.Required("unique_id"): cv.string,
        probatio.Required("color_modes"): probatio.All(
            cv.ensure_list,
            [probatio.In([m.value for m in ColorMode])],
        ),
        probatio.Optional("min_color_temp_kelvin"): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1000, max=10000)
        ),
        probatio.Optional("max_color_temp_kelvin"): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1000, max=10000)
        ),
    }
)

DEFAULT_DEVICES: list[dict[str, object]] = [
    {
        "name": "Demo White Only",
        "unique_id": "demo_white_only",
        "color_modes": [ColorMode.BRIGHTNESS.value],
    },
    {
        "name": "Demo White CT",
        "unique_id": "demo_white_ct",
        "color_modes": [ColorMode.COLOR_TEMP.value],
        "min_color_temp_kelvin": 2700,
        "max_color_temp_kelvin": 6500,
    },
    {
        "name": "Demo RGBW",
        "unique_id": "demo_rgbw",
        "color_modes": [ColorMode.RGBW.value],
    },
    {
        "name": "Demo Tradfri",
        "unique_id": "demo_tradfri",
        "color_modes": [ColorMode.COLOR_TEMP.value],
        "min_color_temp_kelvin": 2700,
        "max_color_temp_kelvin": 6500,
    },
]

_MODE_PRIORITY = [
    ColorMode.COLOR_TEMP,
    ColorMode.RGBWW,
    ColorMode.RGBW,
    ColorMode.RGB,
    ColorMode.XY,
    ColorMode.HS,
    ColorMode.WHITE,
    ColorMode.BRIGHTNESS,
    ColorMode.ONOFF,
    ColorMode.UNKNOWN,
]


def _primary_mode(modes: list[ColorMode]) -> ColorMode:
    for candidate in _MODE_PRIORITY:
        if candidate in modes:
            return candidate
    return ColorMode.UNKNOWN


def _feature_label(modes: list[ColorMode]) -> str:
    primary = _primary_mode(modes)
    labels: dict[ColorMode, str] = {
        ColorMode.COLOR_TEMP: "Color Temperature",
        ColorMode.RGBWW: "RGBWW",
        ColorMode.RGBW: "RGBW",
        ColorMode.RGB: "RGB",
        ColorMode.XY: "XY",
        ColorMode.HS: "HS",
        ColorMode.WHITE: "White",
        ColorMode.BRIGHTNESS: "Brightness",
        ColorMode.ONOFF: "On/Off",
    }
    return labels.get(primary, "Unknown")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SimulatedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    device_cfgs: list[dict[str, object]] = entry.data.get(CONF_SIMULATED_DEVICES) or DEFAULT_DEVICES
    async_add_entities(
        [SimulatedLightDevice.from_config(cfg) for cfg in device_cfgs],
        update_before_add=False,
    )


class SimulatedLightDevice(LightEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

    def __init__(
        self,
        name: str,
        unique_id: str,
        color_modes: list[ColorMode],
        min_color_temp_kelvin: int | None = None,
        max_color_temp_kelvin: int | None = None,
    ) -> None:
        self._attr_unique_id = unique_id
        self._color_modes = frozenset(color_modes)
        self._attr_supported_color_modes = set(color_modes)
        self._attr_supported_features = LightEntityFeature.TRANSITION
        self._active_color_mode = _primary_mode(color_modes)
        self._attr_color_mode = self._active_color_mode
        if ColorMode.COLOR_TEMP in self._color_modes:
            if min_color_temp_kelvin is not None:
                self._attr_min_color_temp_kelvin = min_color_temp_kelvin
            if max_color_temp_kelvin is not None:
                self._attr_max_color_temp_kelvin = max_color_temp_kelvin
        self._attr_is_on = False
        self._attr_brightness: int | None = None
        self._attr_color_temp_kelvin: int | None = None
        self._attr_hs_color: tuple[float, float] | None = None
        self._attr_rgbw_color: tuple[int, int, int, int] | None = None
        self._attr_rgbww_color: tuple[int, int, int, int, int] | None = None
        feature_label = _feature_label(color_modes)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, unique_id)},
            name=name,
            manufacturer="Adaptive Lighting Redux",
            model=f"Simulated Light (for testing) {feature_label}",
        )

    @classmethod
    def from_config(cls, cfg: Mapping[str, object]) -> SimulatedLightDevice:
        return cls(
            name=cast("str", cfg["name"]),
            unique_id=cast("str", cfg["unique_id"]),
            color_modes=[ColorMode(m) for m in cast("Sequence[str]", cfg["color_modes"])],
            min_color_temp_kelvin=cast("int | None", cfg.get("min_color_temp_kelvin")),
            max_color_temp_kelvin=cast("int | None", cfg.get("max_color_temp_kelvin")),
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is None:
            return
        self._attr_is_on = last.state == STATE_ON
        attrs = last.attributes
        if (b := attrs.get(ATTR_BRIGHTNESS)) is not None:
            self._attr_brightness = int(b)
        if (ct := attrs.get("color_temp_kelvin")) is not None:
            self._attr_color_temp_kelvin = int(ct)
        if (hs := attrs.get(ATTR_HS_COLOR)) is not None:
            self._attr_hs_color = cast("tuple[float, float]", tuple(hs))
        if (rgbw := attrs.get(ATTR_RGBW_COLOR)) is not None:
            self._attr_rgbw_color = cast("tuple[int, int, int, int]", tuple(rgbw))
        if (rgbww := attrs.get(ATTR_RGBWW_COLOR)) is not None:
            self._attr_rgbww_color = cast("tuple[int, int, int, int, int]", tuple(rgbww))

    async def async_turn_on(self, **kwargs: object) -> None:
        self._attr_is_on = True
        if ATTR_BRIGHTNESS in kwargs:
            self._attr_brightness = int(cast("int | float | str", kwargs[ATTR_BRIGHTNESS]))
        if ATTR_COLOR_TEMP_KELVIN in kwargs and ColorMode.COLOR_TEMP in self._color_modes:
            self._attr_color_temp_kelvin = int(cast("int | float | str", kwargs[ATTR_COLOR_TEMP_KELVIN]))
        if ATTR_HS_COLOR in kwargs and ColorMode.HS in self._color_modes:
            self._attr_hs_color = cast("tuple[float, float]", kwargs[ATTR_HS_COLOR])
        if ATTR_RGBW_COLOR in kwargs and ColorMode.RGBW in self._color_modes:
            self._attr_rgbw_color = cast("tuple[int, int, int, int]", kwargs[ATTR_RGBW_COLOR])
        if ATTR_RGBWW_COLOR in kwargs and ColorMode.RGBWW in self._color_modes:
            self._attr_rgbww_color = cast("tuple[int, int, int, int, int]", kwargs[ATTR_RGBWW_COLOR])
        _ = kwargs.get(ATTR_TRANSITION)
        self._attr_color_mode = self._active_color_mode
        if self.hass is not None:
            self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: object) -> None:
        self._attr_is_on = False
        if self.hass is not None:
            self.async_write_ha_state()

    async def async_toggle(self, **kwargs: object) -> None:
        if self._attr_is_on:
            await self.async_turn_off(**kwargs)
        else:
            await self.async_turn_on(**kwargs)
