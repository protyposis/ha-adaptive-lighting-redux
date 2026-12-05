"""Verify that light capability and group lookups follow Home Assistant state."""

from __future__ import annotations

from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.adaptive_lighting_redux.capability_checker import CapabilityChecker
from custom_components.adaptive_lighting_redux.group_expansion import extract_target_entity_ids, is_light_group


async def test_capability_fetch_uses_current_light_state(hass: HomeAssistant) -> None:
    checker = CapabilityChecker()
    entity_id = "light.kitchen"
    assert await checker.async_fetch(hass, entity_id) is None

    hass.states.async_set(entity_id, STATE_OFF, {"supported_color_modes": ["color_temp"]})
    result = await checker.async_fetch(hass, entity_id)
    assert result is not None
    assert result.supports_color_temp
    assert checker.get_cached(entity_id) is result


async def test_light_group_target_cache_invalidates_after_registry_removal(hass: HomeAssistant) -> None:
    registry = er.async_get(hass)
    group = registry.async_get_or_create("light", "group", "kitchen")
    hass.states.async_set(group.entity_id, STATE_ON, {ATTR_ENTITY_ID: "light.pendant"})
    assert is_light_group(hass, group.entity_id)
    assert is_light_group(hass, group.entity_id)
    assert extract_target_entity_ids(hass, {ATTR_ENTITY_ID: group.entity_id}) == ["light.pendant"]

    registry.async_remove(group.entity_id)
    await hass.async_block_till_done()
    assert not is_light_group(hass, group.entity_id)
