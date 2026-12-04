"""Repairs flow for Adaptive Lighting Redux.

Detects per-light subentries whose target `light` entity has been removed
from Home Assistant and offers the user a one-click fix that deletes the
orphaned subentry.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity_registry import EVENT_ENTITY_REGISTRY_UPDATED

from ._validation import vol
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
def async_check_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Create or clear missing-light issues for every light subentry in `entry`."""
    if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
        return

    controller_name = entry.title or entry.entry_id

    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_LIGHT:
            continue
        entity_id = subentry.data.get(CONF_LIGHT_ENTITY_ID, "")
        issue_id = _issue_id(entry.entry_id, subentry.subentry_id)

        if not entity_id or not _entity_exists(hass, entity_id):
            ir.async_create_issue(
                hass,
                DOMAIN,
                issue_id,
                is_fixable=True,
                severity=ir.IssueSeverity.WARNING,
                translation_key="missing_light",
                translation_placeholders={
                    "entity_id": entity_id or "(unset)",
                    "controller_name": controller_name,
                },
                data={
                    "entry_id": entry.entry_id,
                    "subentry_id": subentry.subentry_id,
                },
            )
        else:
            ir.async_delete_issue(hass, DOMAIN, issue_id)


@callback
def async_register_entry_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Rescan the given entry whenever the entity registry changes."""
    if entry.data.get("entry_type") == ENTRY_TYPE_SIMULATED:
        return

    @callback
    def _on_registry_updated(_event: Event[Any]) -> None:
        async_check_entry(hass, entry)

    entry.async_on_unload(hass.bus.async_listen(str(EVENT_ENTITY_REGISTRY_UPDATED), _on_registry_updated))
    async_check_entry(hass, entry)


class MissingLightRepairFlow(RepairsFlow):
    """Confirm-and-remove flow for an orphaned light subentry."""

    def __init__(self, entry_id: str, subentry_id: str) -> None:
        self._entry_id = entry_id
        self._subentry_id = subentry_id

    @callback
    def _async_get_placeholders(self) -> dict[str, str]:
        issue_registry = ir.async_get(self.hass)
        issue = issue_registry.async_get_issue(DOMAIN, _issue_id(self._entry_id, self._subentry_id))
        if issue is None or issue.translation_placeholders is None:
            return {}
        return dict(issue.translation_placeholders)

    async def async_step_init(self, user_input: dict[str, str] | None = None) -> Mapping[str, object]:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, str] | None = None) -> Mapping[str, object]:
        entry: ConfigEntry | None = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None:
            return self.async_abort(reason="entry_gone")

        subentry: ConfigSubentry | None = entry.subentries.get(self._subentry_id)
        if subentry is None:
            return self.async_abort(reason="subentry_gone")

        if user_input is not None:
            self.hass.config_entries.async_remove_subentry(entry, self._subentry_id)
            ir.async_delete_issue(self.hass, DOMAIN, _issue_id(self._entry_id, self._subentry_id))
            return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders=self._async_get_placeholders(),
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
