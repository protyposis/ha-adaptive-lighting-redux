"""Repairs flow for Adaptive Lighting Redux.

Detects per-light subentries whose target `light` entity has been removed
from Home Assistant and offers the user a one-click fix that deletes the
orphaned subentry.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import probatio
from homeassistant.components.light.const import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_state_added_domain, async_track_state_removed_domain

from .const import CONF_LIGHT_ENTITY_ID, DOMAIN, ENTRY_TYPE_SIMULATED, SUBENTRY_TYPE_LIGHT

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry, ConfigSubentry

ISSUE_PREFIX = "missing_light_"


def _issue_id(entry_id: str, subentry_id: str) -> str:
    return f"{ISSUE_PREFIX}{entry_id}_{subentry_id}"


@callback
def _entity_exists(hass: HomeAssistant, entity_id: str) -> bool:
    """Return True if `entity_id` is known to HA (registry or state)."""
    if hass.states.get(entity_id) is not None:
        return True
    return er.async_get(hass).async_get(entity_id) is not None


@callback
def _async_check_light(hass: HomeAssistant, entry: ConfigEntry, subentry: ConfigSubentry) -> None:
    entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
    issue_id = _issue_id(entry.entry_id, subentry.subentry_id)
    if entity_id and _entity_exists(hass, entity_id):
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return

    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        config_entry_id=entry.entry_id,
        is_fixable=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key="missing_light",
        translation_placeholders={
            "entity_id": entity_id or "(unset)",
            "controller_name": entry.title or entry.entry_id,
        },
        data={"entry_id": entry.entry_id, "subentry_id": subentry.subentry_id},
    )


@callback
def async_check_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Recheck the controller's lights and clear issues for removed subentries."""
    if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
        return

    with ir.async_refresh_issues(hass, DOMAIN, issue_id_pattern=re.escape(_issue_id(entry.entry_id, ""))):
        for subentry in entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_TYPE_LIGHT:
                _async_check_light(hass, entry, subentry)


@callback
def async_register_entry_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Watch for lights appearing or disappearing in the registry or state machine."""
    if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
        return

    @callback
    def _check_matching_lights(*entity_ids: str) -> None:
        for subentry in entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_TYPE_LIGHT and subentry.data.get(CONF_LIGHT_ENTITY_ID) in entity_ids:
                _async_check_light(hass, entry, subentry)

    @callback
    def _on_registry_updated(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        entity_id = event.data["entity_id"]
        if not entity_id.startswith(f"{LIGHT_DOMAIN}."):
            return
        if event.data["action"] == "update":
            if old_entity_id := event.data.get("old_entity_id"):
                _check_matching_lights(entity_id, old_entity_id)
        else:
            _check_matching_lights(entity_id)

    @callback
    def _on_state_added_or_removed(event: Event[EventStateChangedData]) -> None:
        _check_matching_lights(event.data["entity_id"])

    entry.async_on_unload(hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, _on_registry_updated))
    entry.async_on_unload(async_track_state_added_domain(hass, LIGHT_DOMAIN, _on_state_added_or_removed))
    entry.async_on_unload(async_track_state_removed_domain(hass, LIGHT_DOMAIN, _on_state_added_or_removed))
    async_check_entry(hass, entry)


class MissingLightRepairFlow(RepairsFlow):
    """Confirm-and-remove flow for an orphaned light subentry."""

    def __init__(self, entry_id: str, subentry_id: str) -> None:
        self._entry_id = entry_id
        self._subentry_id = subentry_id
        self._shown_entity_id: str | None = None

    async def async_step_init(self, user_input: dict[str, str] | None = None) -> RepairsFlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, str] | None = None) -> RepairsFlowResult:
        entry: ConfigEntry | None = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None:
            return self.async_abort(reason="entry_gone")

        subentry: ConfigSubentry | None = entry.subentries.get(self._subentry_id)
        if subentry is None or subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            return self.async_abort(reason="subentry_gone")

        entity_id: str = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        issue_id = _issue_id(self._entry_id, self._subentry_id)
        if entity_id and _entity_exists(self.hass, entity_id):
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return self.async_abort(reason="light_returned")
        if self._shown_entity_id is not None and self._shown_entity_id != entity_id:
            return self.async_abort(reason="light_changed")

        if user_input is not None:
            self.hass.config_entries.async_remove_subentry(entry, self._subentry_id)
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return self.async_create_entry(title="", data={})

        self._shown_entity_id = entity_id
        return self.async_show_form(
            step_id="confirm",
            data_schema=probatio.Schema({}),
            description_placeholders={
                "entity_id": entity_id or "(unset)",
                "controller_name": entry.title or entry.entry_id,
            },
        )


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Create a repair flow for the given issue."""
    if not issue_id.startswith(ISSUE_PREFIX):
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="repair_unknown",
            translation_placeholders={"issue_id": issue_id},
        )
    if not data or "entry_id" not in data or "subentry_id" not in data:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="repair_missing_data",
            translation_placeholders={"issue_id": issue_id},
        )
    entry_id = data["entry_id"]
    subentry_id = data["subentry_id"]
    if not isinstance(entry_id, str) or not isinstance(subentry_id, str):
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="repair_invalid_data",
            translation_placeholders={"issue_id": issue_id},
        )
    return MissingLightRepairFlow(entry_id, subentry_id)
