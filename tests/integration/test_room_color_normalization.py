"""Integration test: room color normalization clamps CT to per-room intersection."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_COLOR_TEMP_KELVIN, LightEntity
from homeassistant.components.light.const import ColorMode
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, setup_test_component_platform

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_BRIGHTNESS_MODE,
    CONF_CONTROLLER_NAME,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_ROOM_COLOR_NORMALIZATION,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
    DEFAULT_OFFSET_MINUTES,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_TRANSITION,
    DOMAIN,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    BrightnessMode,
)


def _base_options(*, normalization: bool) -> dict[str, object]:
    return {
        CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
        CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
        CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
        CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
        CONF_BRIGHTNESS_MODE: BrightnessMode.NATURAL,
        CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
        CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
        CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
        CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
        CONF_TRANSITION: DEFAULT_TRANSITION,
        CONF_INTERVAL: DEFAULT_INTERVAL,
        CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
        CONF_ROOM_COLOR_NORMALIZATION: normalization,
    }


class _CTLight(LightEntity):
    _attr_should_poll = False

    def __init__(self, entity_id: str, *, min_kelvin: int, max_kelvin: int) -> None:
        self.entity_id = entity_id
        self._attr_unique_id = entity_id.replace(".", "_")
        self._attr_name = entity_id.removeprefix("light.").replace("_", " ").title()
        self._attr_supported_color_modes = {ColorMode.COLOR_TEMP}
        self._attr_color_mode = ColorMode.COLOR_TEMP
        self._attr_min_color_temp_kelvin = min_kelvin
        self._attr_max_color_temp_kelvin = max_kelvin
        self._attr_is_on = True
        self._attr_brightness = 180
        self._attr_color_temp_kelvin = min_kelvin
        self.turn_on_calls: list[dict[str, object]] = []

    async def async_turn_on(self, **kwargs: object) -> None:
        self.turn_on_calls.append(dict(kwargs))
        self._attr_is_on = True
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        if isinstance(brightness, int):
            self._attr_brightness = brightness
        color_temp = kwargs.get(ATTR_COLOR_TEMP_KELVIN)
        if isinstance(color_temp, int):
            self._attr_color_temp_kelvin = color_temp
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: object) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()


def _mock_location() -> MagicMock:
    location = MagicMock()
    location.observer.latitude = 52.0
    location.observer.longitude = 4.0
    location.timezone = "UTC"
    return location


def _controller_entry(
    hass: HomeAssistant,
    *,
    options: dict[str, object],
    entity_ids: list[str],
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Controller",
        data={CONF_CONTROLLER_NAME: "Test Controller"},
        options=options,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": entity_id,
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: entity_id},
            }
            for entity_id in entity_ids
        ],
    )
    entry.add_to_hass(hass)
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, lights: list[_CTLight]) -> None:
    setup_test_component_platform(hass, "light", lights)
    assert await async_setup_component(hass, "light", {"light": [{"platform": "test"}]})
    await hass.async_block_till_done()
    with patch(
        "homeassistant.helpers.sun.get_astral_location",
        return_value=(_mock_location(), 0),
    ):
        if entry.state is ConfigEntryState.NOT_LOADED:
            await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


def _assign_area(hass: HomeAssistant, entity_id: str, area_name: str) -> None:
    area = ar.async_get(hass).async_get_area_by_name(area_name) or ar.async_get(hass).async_create(area_name)
    er.async_get(hass).async_update_entity(entity_id, area_id=area.id)


async def test_room_clamp_caps_kelvin_to_intersection(hass: HomeAssistant) -> None:
    """Two CT lights in the same area: emitted kelvin must fall within the intersection."""
    narrow = _CTLight("light.narrow", min_kelvin=2000, max_kelvin=4000)
    wide = _CTLight("light.wide", min_kelvin=2000, max_kelvin=6500)
    entry = _controller_entry(
        hass,
        options=_base_options(normalization=True),
        entity_ids=["light.narrow", "light.wide"],
    )
    await _setup(hass, entry, [narrow, wide])
    _assign_area(hass, "light.narrow", "Living Room")
    _assign_area(hass, "light.wide", "Living Room")

    patch_narrow = await entry.runtime_data.async_compute_adaptive_patch("light.narrow")
    patch_wide = await entry.runtime_data.async_compute_adaptive_patch("light.wide")
    assert patch_narrow is not None
    assert patch_wide is not None

    kelvin_narrow = patch_narrow.get(ATTR_COLOR_TEMP_KELVIN)
    kelvin_wide = patch_wide.get(ATTR_COLOR_TEMP_KELVIN)
    assert isinstance(kelvin_narrow, int)
    assert isinstance(kelvin_wide, int)
    # Intersection is [2000, 4000]; both lights must report a kelvin within it.
    assert 2000 <= kelvin_narrow <= 4000
    assert 2000 <= kelvin_wide <= 4000
    # And both must agree because the clamp is computed from the same intersection.
    assert kelvin_narrow == kelvin_wide


async def test_room_clamp_disabled_when_flag_off(hass: HomeAssistant) -> None:
    """With the flag off, a wider-range light follows the controller's full range."""
    narrow = _CTLight("light.narrow_off", min_kelvin=2000, max_kelvin=4000)
    wide = _CTLight("light.wide_off", min_kelvin=2000, max_kelvin=6500)
    entry = _controller_entry(
        hass,
        options=_base_options(normalization=False),
        entity_ids=["light.narrow_off", "light.wide_off"],
    )
    await _setup(hass, entry, [narrow, wide])
    _assign_area(hass, "light.narrow_off", "Bedroom")
    _assign_area(hass, "light.wide_off", "Bedroom")

    patch_wide = await entry.runtime_data.async_compute_adaptive_patch("light.wide_off")
    assert patch_wide is not None
    kelvin_wide = patch_wide.get(ATTR_COLOR_TEMP_KELVIN)
    assert isinstance(kelvin_wide, int)
    # Wide light's own per-light cap is 6500, so it can reach kelvin > 4000 when the
    # sun is high. We can't assert a specific value (depends on time), but we CAN
    # assert it is allowed to exceed the narrow light's max when normalization is off.
    # Compute narrow's emitted kelvin too: with the flag off they may differ.
    patch_narrow = await entry.runtime_data.async_compute_adaptive_patch("light.narrow_off")
    assert patch_narrow is not None
    kelvin_narrow = patch_narrow.get(ATTR_COLOR_TEMP_KELVIN)
    assert isinstance(kelvin_narrow, int)
    # Narrow is always capped by its own capability max (4000); wide can be >= narrow.
    assert kelvin_wide >= kelvin_narrow
    assert kelvin_narrow <= 4000


async def test_room_clamp_independent_per_room(hass: HomeAssistant) -> None:
    """Two rooms with different CT lights get independent clamps."""
    a1 = _CTLight("light.a1", min_kelvin=2000, max_kelvin=4000)
    a2 = _CTLight("light.a2", min_kelvin=2000, max_kelvin=6500)
    b1 = _CTLight("light.b1", min_kelvin=2200, max_kelvin=5000)
    b2 = _CTLight("light.b2", min_kelvin=2200, max_kelvin=6500)
    entry = _controller_entry(
        hass,
        options=_base_options(normalization=True),
        entity_ids=["light.a1", "light.a2", "light.b1", "light.b2"],
    )
    await _setup(hass, entry, [a1, a2, b1, b2])
    _assign_area(hass, "light.a1", "Room A")
    _assign_area(hass, "light.a2", "Room A")
    _assign_area(hass, "light.b1", "Room B")
    _assign_area(hass, "light.b2", "Room B")

    patches = {
        eid: await entry.runtime_data.async_compute_adaptive_patch(eid)
        for eid in ("light.a1", "light.a2", "light.b1", "light.b2")
    }
    kelvins = {eid: p.get(ATTR_COLOR_TEMP_KELVIN) for eid, p in patches.items() if p is not None}

    # Room A intersection is [2000, 4000]; both A lights agree within it.
    assert kelvins["light.a1"] == kelvins["light.a2"]
    assert isinstance(kelvins["light.a1"], int)
    assert 2000 <= kelvins["light.a1"] <= 4000
    # Room B intersection is [2200, 5000]; both B lights agree within it.
    assert kelvins["light.b1"] == kelvins["light.b2"]
    assert isinstance(kelvins["light.b1"], int)
    assert 2200 <= kelvins["light.b1"] <= 5000
