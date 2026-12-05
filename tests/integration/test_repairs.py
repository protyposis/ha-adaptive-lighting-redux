"""End-to-end integration test for the repairs flow.

Drives the full HA path: setup loaded entry -> registry listener fires
-> issue created in real issue_registry -> fix flow removes subentry
-> issue auto-cleared on next rescan.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adaptive_lighting_redux.const import (
    CONF_CONTROLLER_NAME,
    CONF_LIGHT_ENTITY_ID,
    DOMAIN,
    SUBENTRY_TYPE_LIGHT,
)
from custom_components.adaptive_lighting_redux.repairs import (
    ISSUE_PREFIX,
    MissingLightRepairFlow,
    _issue_id,
    async_create_fix_flow,
)


@pytest.fixture
def entry_with_orphaned_light(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Living Room",
        data={CONF_CONTROLLER_NAME: "Living Room"},
        options={},
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "light.ghost",
                "data": {CONF_LIGHT_ENTITY_ID: "light.ghost"},
                "unique_id": None,
            },
        ],
    )
    entry.add_to_hass(hass)
    return entry


async def _load(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    with patch("homeassistant.helpers.sun.get_astral_location"):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def test_orphaned_subentry_creates_issue_on_setup(
    hass: HomeAssistant, entry_with_orphaned_light: MockConfigEntry
) -> None:
    await _load(hass, entry_with_orphaned_light)

    subentry_id = next(iter(entry_with_orphaned_light.subentries))
    issue_id = _issue_id(entry_with_orphaned_light.entry_id, subentry_id)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)

    assert issue is not None
    assert issue.is_fixable is True
    assert issue.translation_key == "missing_light"
    assert issue.translation_placeholders == {
        "entity_id": "light.ghost",
        "controller_name": "Living Room",
    }


async def test_fix_flow_removes_subentry_and_clears_issue(
    hass: HomeAssistant, entry_with_orphaned_light: MockConfigEntry
) -> None:
    await _load(hass, entry_with_orphaned_light)
    subentry_id = next(iter(entry_with_orphaned_light.subentries))
    issue_id = _issue_id(entry_with_orphaned_light.entry_id, subentry_id)

    flow = await async_create_fix_flow(
        hass,
        issue_id,
        {"entry_id": entry_with_orphaned_light.entry_id, "subentry_id": subentry_id},
    )
    assert isinstance(flow, MissingLightRepairFlow)
    flow.hass = hass
    flow.handler = DOMAIN
    flow.context = {"issue_id": issue_id}

    show_form = await flow.async_step_init()
    assert show_form.get("type") == "form"
    assert show_form.get("step_id") == "confirm"

    confirm = await flow.async_step_confirm(user_input={})
    assert confirm.get("type") == "create_entry"
    await hass.async_block_till_done()

    assert subentry_id not in entry_with_orphaned_light.subentries
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_issue_clears_when_entity_appears(
    hass: HomeAssistant, entry_with_orphaned_light: MockConfigEntry
) -> None:
    await _load(hass, entry_with_orphaned_light)
    subentry_id = next(iter(entry_with_orphaned_light.subentries))
    issue_id = _issue_id(entry_with_orphaned_light.entry_id, subentry_id)
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    er.async_get(hass).async_get_or_create(
        domain="light",
        platform="test",
        unique_id="ghost-bulb",
        suggested_object_id="ghost",
    )
    await hass.async_block_till_done()

    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_attached_light_creates_no_issue(hass: HomeAssistant) -> None:
    er.async_get(hass).async_get_or_create(
        domain="light",
        platform="test",
        unique_id="real-bulb",
        suggested_object_id="real",
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bedroom",
        data={CONF_CONTROLLER_NAME: "Bedroom"},
        options={},
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "light.real",
                "data": {CONF_LIGHT_ENTITY_ID: "light.real"},
                "unique_id": None,
            },
        ],
    )
    entry.add_to_hass(hass)
    await _load(hass, entry)

    subentry_id = next(iter(entry.subentries))
    issue_id = _issue_id(entry.entry_id, subentry_id)
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None
    assert not any(i.issue_id.startswith(ISSUE_PREFIX) for i in ir.async_get(hass).issues.values())


async def test_fix_flow_clears_subentry_from_device_registry(hass: HomeAssistant) -> None:
    """Removing an orphaned subentry must detach it from the underlying light's device.

    Gold-scale stale-devices rule: subentry removal must not leave dangling
    config_subentry_id references on the light's device-registry entry.
    """
    light_entry = MockConfigEntry(domain="test_light_owner", title="Light Owner")
    light_entry.add_to_hass(hass)
    device_reg = dr.async_get(hass)
    light_device = device_reg.async_get_or_create(
        config_entry_id=light_entry.entry_id,
        identifiers={("test_light_owner", "bulb-1")},
        name="Real Bulb",
    )
    er.async_get(hass).async_get_or_create(
        domain="light",
        platform="test",
        unique_id="bulb-1",
        suggested_object_id="real",
        device_id=light_device.id,
        config_entry=light_entry,
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Living Room",
        data={CONF_CONTROLLER_NAME: "Living Room"},
        options={},
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "light.real",
                "data": {CONF_LIGHT_ENTITY_ID: "light.real"},
                "unique_id": None,
            },
        ],
    )
    entry.add_to_hass(hass)
    await _load(hass, entry)
    subentry_id = next(iter(entry.subentries))
    await hass.async_block_till_done()

    attached = device_reg.async_get(light_device.id)
    assert attached is not None
    assert entry.entry_id in attached.config_entries
    assert subentry_id in attached.config_entries_subentries.get(entry.entry_id, set())

    er.async_get(hass).async_remove("light.real")
    await hass.async_block_till_done()

    issue_id = _issue_id(entry.entry_id, subentry_id)
    flow = await async_create_fix_flow(
        hass,
        issue_id,
        {"entry_id": entry.entry_id, "subentry_id": subentry_id},
    )
    assert isinstance(flow, MissingLightRepairFlow)
    flow.hass = hass
    flow.handler = DOMAIN
    flow.context = {"issue_id": issue_id}
    await flow.async_step_init()
    await flow.async_step_confirm(user_input={})
    await hass.async_block_till_done()

    cleaned = device_reg.async_get(light_device.id)
    assert cleaned is not None
    assert subentry_id not in cleaned.config_entries_subentries.get(entry.entry_id, set())
