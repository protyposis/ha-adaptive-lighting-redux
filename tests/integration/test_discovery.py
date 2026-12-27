"""Exercise Home Assistant's discovery flow for newly registered lights."""

from __future__ import annotations

import pytest
from homeassistant.config_entries import (
    SOURCE_IGNORE,
    SOURCE_IMPORT,
    SOURCE_INTEGRATION_DISCOVERY,
    SOURCE_USER,
    ConfigEntryDisabler,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adaptive_lighting_redux.const import (
    CONF_LIGHT_ENTITY_ID,
    DOMAIN,
    ENTRY_TYPE_SIMULATED,
    SUBENTRY_TYPE_LIGHT,
)


async def test_new_light_discovery_adds_to_selected_controller(hass: HomeAssistant) -> None:
    first = MockConfigEntry(domain=DOMAIN, title="First")
    second = MockConfigEntry(domain=DOMAIN, title="Second")
    first.add_to_hass(hass)
    second.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create("light", "test", "existing")
    await hass.async_block_till_done()
    assert await async_setup_component(hass, DOMAIN, {})

    registry.async_get_or_create("light", "group", "group")
    registry.async_get_or_create("light", "test", "disabled", disabled_by=er.RegistryEntryDisabler.USER)
    registry.async_get_or_create("switch", "test", "switch")
    light = registry.async_get_or_create("light", "test", "new", original_name="Desk Lamp")
    await hass.async_block_till_done()

    (flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    context = flow.get("context", {})
    assert context.get("source") == SOURCE_INTEGRATION_DISCOVERY
    assert context.get("title_placeholders") == {"name": "Desk Lamp"}
    assert not first.subentries
    assert not second.subentries

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"controller": second.entry_id})
    await hass.async_block_till_done()

    assert result.get("reason") == "discovered_light_added"
    assert not first.subentries
    (subentry,) = second.subentries.values()
    assert subentry.subentry_type == SUBENTRY_TYPE_LIGHT
    assert subentry.data[CONF_LIGHT_ENTITY_ID] == light.entity_id
    assert subentry.title == "Desk Lamp"
    assert light.entity_id in second.runtime_data.managed_entity_ids
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2


@pytest.mark.parametrize("change", ["remove", "attach", "attach_pending", "ignore"])
async def test_new_light_discovery_rechecks_eligibility(hass: HomeAssistant, change: str) -> None:
    controller = MockConfigEntry(domain=DOMAIN, title="Controller")
    controller.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    registry = er.async_get(hass)
    light = registry.async_get_or_create("light", "test", "new")
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    if change == "attach":
        await hass.config_entries.flow.async_configure(flow["flow_id"])
    elif change == "attach_pending":
        registry.async_get_or_create("light", "test", "unattached", original_name="Unattached")
        await hass.async_block_till_done()

    if change == "ignore":
        unique_id = flow.get("context", {}).get("unique_id")
        assert unique_id is not None
        await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_IGNORE},
            data={"title": "Ignored light", "unique_id": unique_id},
        )
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_INTEGRATION_DISCOVERY}, data={"entity_registry_id": light.id}
        )
        assert result.get("type") == FlowResultType.ABORT
        assert not controller.subentries
        return

    if change == "remove":
        registry.async_remove(light.entity_id)
        expected_reason = "discovered_light_unavailable"
    else:
        manual_flow = await hass.config_entries.subentries.async_init(
            (controller.entry_id, SUBENTRY_TYPE_LIGHT), context={"source": SOURCE_USER}
        )
        manual_result = await hass.config_entries.subentries.async_configure(
            manual_flow["flow_id"],
            {"light": {CONF_LIGHT_ENTITY_ID: [light.entity_id]}, "control_mode": {}, "manual_adjust": {}},
        )
        assert manual_result.get("type") is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
        if change == "attach_pending":
            (remaining,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
            assert remaining.get("context", {}).get("title_placeholders") == {"name": "Unattached"}
            assert len(controller.subentries) == 1
            result = await hass.config_entries.flow.async_init(
                DOMAIN, context={"source": SOURCE_INTEGRATION_DISCOVERY}, data={"entity_registry_id": light.id}
            )
            assert result.get("reason") == "discovered_light_already_attached"
            return
        expected_reason = "discovered_light_already_attached"

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"controller": controller.entry_id})
    assert result.get("reason") == expected_reason
    assert len(controller.subentries) == (1 if change == "attach" else 0)


async def test_new_light_discovery_requires_a_ui_controller(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, title="YAML controller", source=SOURCE_IMPORT).add_to_hass(hass)
    MockConfigEntry(domain=DOMAIN, title="Simulated", data={"entry_type": ENTRY_TYPE_SIMULATED}).add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    er.async_get(hass).async_get_or_create("light", "test", "new")
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)


@pytest.mark.parametrize("all_attached", [False, True])
async def test_manual_confirmation_skips_light_attached_through_discovery(
    hass: HomeAssistant, all_attached: bool
) -> None:
    first = MockConfigEntry(domain=DOMAIN, title="First")
    second = MockConfigEntry(domain=DOMAIN, title="Second")
    first.add_to_hass(hass)
    second.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})

    discovered = er.async_get(hass).async_get_or_create("light", "test", "new")
    await hass.async_block_till_done()
    (discovery_flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)

    manual = await hass.config_entries.subentries.async_init(
        (first.entry_id, SUBENTRY_TYPE_LIGHT), context={"source": SOURCE_USER}
    )
    manual = await hass.config_entries.subentries.async_configure(
        manual["flow_id"],
        {
            "light": {CONF_LIGHT_ENTITY_ID: [discovered.entity_id, "light.other"]},
            "control_mode": {},
            "manual_adjust": {},
        },
    )
    assert manual.get("type") == FlowResultType.MENU

    result = await hass.config_entries.flow.async_configure(discovery_flow["flow_id"], {"controller": second.entry_id})
    assert result.get("reason") == "discovered_light_added"
    if all_attached:
        other = await hass.config_entries.subentries.async_init(
            (second.entry_id, SUBENTRY_TYPE_LIGHT), context={"source": SOURCE_USER}
        )
        other = await hass.config_entries.subentries.async_configure(
            other["flow_id"],
            {"light": {CONF_LIGHT_ENTITY_ID: ["light.other"]}, "control_mode": {}, "manual_adjust": {}},
        )
        assert other.get("type") == FlowResultType.CREATE_ENTRY

    manual = await hass.config_entries.subentries.async_configure(manual["flow_id"], {"next_step_id": "confirm"})
    assert manual.get("reason") == ("auto_split_no_new_members" if all_attached else "auto_split_complete")
    assert [subentry.data[CONF_LIGHT_ENTITY_ID] for subentry in first.subentries.values()] == (
        [] if all_attached else ["light.other"]
    )


async def test_discovery_recovers_after_selected_controller_is_disabled(hass: HomeAssistant) -> None:
    first = MockConfigEntry(domain=DOMAIN, title="First")
    second = MockConfigEntry(domain=DOMAIN, title="Second")
    first.add_to_hass(hass)
    second.add_to_hass(hass)
    registry = er.async_get(hass)
    light = registry.async_get_or_create("light", "test", "desk")
    await hass.async_block_till_done()
    assert await async_setup_component(hass, DOMAIN, {})

    malformed = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_INTEGRATION_DISCOVERY}, data={"entity_registry_id": 1}
    )
    assert malformed.get("reason") == "discovered_light_unavailable"
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_INTEGRATION_DISCOVERY}, data={"entity_registry_id": light.id}
    )
    assert await hass.config_entries.async_set_disabled_by(first.entry_id, ConfigEntryDisabler.USER)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"controller": first.entry_id})
    assert result.get("errors") == {"controller": "discovery_controller_unavailable"}
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"controller": second.entry_id})
    assert result.get("reason") == "discovered_light_added"
    assert not first.subentries
    assert len(second.subentries) == 1


@pytest.mark.parametrize("disable", [False, True])
async def test_discovery_withdraws_pending_suggestions_when_last_controller_is_gone(
    hass: HomeAssistant, disable: bool
) -> None:
    first = MockConfigEntry(domain=DOMAIN, title="First")
    second = MockConfigEntry(domain=DOMAIN, title="Second")
    first.add_to_hass(hass)
    second.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})

    entries = hass.config_entries
    flow_manager = entries.flow
    manual = await flow_manager.async_init(DOMAIN, context={"source": SOURCE_USER})
    registry = er.async_get(hass)
    registry.async_get_or_create("light", "test", "first")
    registry.async_get_or_create("light", "test", "second")
    await hass.async_block_till_done()

    context = {"source": SOURCE_INTEGRATION_DISCOVERY}
    pending, opened = flow_manager.async_progress_by_handler(DOMAIN, match_context=context)
    await flow_manager.async_configure(opened["flow_id"])
    for controller, remaining in ((first, 2), (second, 1)):
        if disable:
            assert await entries.async_set_disabled_by(controller.entry_id, ConfigEntryDisabler.USER)
        else:
            await entries.async_remove(controller.entry_id)
        await hass.async_block_till_done()
        assert len(flow_manager.async_progress_by_handler(DOMAIN, match_context=context)) == remaining

    remaining_ids = {flow["flow_id"] for flow in flow_manager.async_progress_by_handler(DOMAIN)}
    assert pending["flow_id"] not in remaining_ids
    assert remaining_ids == {manual["flow_id"], opened["flow_id"]}
    result = await flow_manager.async_configure(opened["flow_id"], {"controller": second.entry_id})
    assert result.get("reason") == "no_discovery_controllers"
