"""Exercise the manual-control action and its registration lifecycle."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.translation import async_get_translations
from homeassistant.setup import async_setup_component

from custom_components.adaptive_lighting_redux.const import (
    DOMAIN,
    SERVICE_SET_MANUAL_CONTROL,
    SERVICE_SET_SCHEDULE,
)
from custom_components.adaptive_lighting_redux.light_adapter import LightAdapter

from ._service_setup import _make_demo_light, _setup_integration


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
