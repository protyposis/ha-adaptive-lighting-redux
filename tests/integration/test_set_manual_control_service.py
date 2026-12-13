"""Exercise the manual-control action and its registration lifecycle."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from astral import Observer
from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.translation import async_get_translations
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, setup_test_component_platform

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_CONTROLLER_NAME,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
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
    SERVICE_SET_MANUAL_CONTROL,
    SERVICE_SET_SCHEDULE,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
)
from custom_components.adaptive_lighting_redux.light_adapter import LightAdapter

_CONTROLLER_OPTIONS = {
    CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
    CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
    CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
    CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
    CONF_TRANSITION: DEFAULT_TRANSITION,
    CONF_INTERVAL: DEFAULT_INTERVAL,
    CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
}

_MOCK_LOCATION = Observer(52.0, 4.0)


async def test_set_manual_control_missing_target_has_translation(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, DOMAIN, {})

    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"manual_control": True},
            blocking=True,
        )

    assert error.value.translation_domain == DOMAIN
    translations = await async_get_translations(hass, "en", "exceptions", {DOMAIN})
    key = f"component.{DOMAIN}.exceptions.{error.value.translation_key}.message"
    assert translations.get(key)


def _make_demo_light(unique_id: str, name: str) -> DemoLight:
    return DemoLight(
        unique_id=unique_id,
        device_name=name,
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )


async def _setup_integration(
    hass: HomeAssistant,
    lights: list[DemoLight],
) -> tuple[MockConfigEntry, list[str]]:
    setup_test_component_platform(hass, "light", lights)
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entity_ids: list[str] = []
    for light in lights:
        assert light.unique_id is not None
        eid = registry.async_get_entity_id("light", "test", light.unique_id)
        assert eid is not None
        entity_ids.append(eid)

    subentries_data = [
        {
            "subentry_type": SUBENTRY_TYPE_LIGHT,
            "title": lights[i].name,
            "unique_id": None,
            "data": {CONF_LIGHT_ENTITY_ID: entity_ids[i]},
        }
        for i in range(len(lights))
    ]

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test Controller",
        data={CONF_CONTROLLER_NAME: "Test Controller"},
        options=_CONTROLLER_OPTIONS,
        subentries_data=subentries_data,
    )
    entry.add_to_hass(hass)

    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=_MOCK_LOCATION,
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    return entry, entity_ids


async def test_set_manual_control_true_marks_light_manual(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("svc_mc_true", "Service MC True")],
        )

    light_entity_id = entity_ids[0]
    managed = entry.runtime_data.get_light(light_entity_id)
    assert managed is not None

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: [light_entity_id], "manual_control": True},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert managed.manual.brightness_manual is True
    assert managed.manual.color_manual is True


async def test_set_manual_control_false_clears_manual_flags(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("svc_mc_false", "Service MC False")],
        )

    light_entity_id = entity_ids[0]
    managed = entry.runtime_data.get_light(light_entity_id)
    assert managed is not None

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: [light_entity_id], "manual_control": True},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert managed.manual.brightness_manual is True

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: [light_entity_id], "manual_control": False},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert managed.manual.brightness_manual is False
    assert managed.manual.color_manual is False


async def test_set_manual_control_ignores_unknown_entity_in_mixed_targets(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [_make_demo_light("svc_mc_unk", "Service MC Unknown")],
        )

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: ["light.not_managed", *entity_ids], "manual_control": True},
        blocking=True,
    )
    await hass.async_block_till_done()
    managed = entry.runtime_data.get_light(entity_ids[0])
    assert managed is not None
    assert managed.manual.brightness_manual


async def test_set_manual_control_two_lights_independent(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, entity_ids = await _setup_integration(
            hass,
            [
                _make_demo_light("svc_mc_ind_a", "Service MC Ind A"),
                _make_demo_light("svc_mc_ind_b", "Service MC Ind B"),
            ],
        )

    managed_a = entry.runtime_data.get_light(entity_ids[0])
    managed_b = entry.runtime_data.get_light(entity_ids[1])
    assert managed_a is not None
    assert managed_b is not None

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {ATTR_ENTITY_ID: [entity_ids[0]], "manual_control": True},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert managed_a.manual.brightness_manual is True
    assert managed_b.manual.brightness_manual is False


async def test_services_registered_after_setup(hass: HomeAssistant) -> None:

    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        await _setup_integration(
            hass,
            [_make_demo_light("svc_reg", "Service Reg")],
        )

    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)


async def test_services_survive_last_controller_unload(hass: HomeAssistant) -> None:
    with patch.object(LightAdapter, "async_apply", AsyncMock()):
        entry, _ = await _setup_integration(
            hass,
            [_make_demo_light("svc_unreg", "Service Unreg")],
        )

    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL)
    assert hass.services.has_service(DOMAIN, SERVICE_SET_SCHEDULE)
    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"controller_id": entry.entry_id, "manual_control": True},
            blocking=True,
        )
    assert error.value.translation_key == "no_managed_target"

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        {"controller_id": entry.entry_id, "manual_control": True},
        blocking=True,
    )
