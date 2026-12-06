"""Offer newly registered lights through Home Assistant discovery."""

from __future__ import annotations

from homeassistant.components.light.const import DOMAIN as LIGHT_DOMAIN
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    SOURCE_IMPORT,
    SOURCE_INTEGRATION_DISCOVERY,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import discovery_flow
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, ENTRY_TYPE_SIMULATED


@callback
def async_get_discovery_controllers(hass: HomeAssistant) -> dict[str, ConfigEntry]:
    """Return controllers that can keep lights added through the UI."""
    return {
        entry.entry_id: entry
        for entry in hass.config_entries.async_entries(DOMAIN, include_ignore=False, include_disabled=False)
        if entry.source != SOURCE_IMPORT and entry.data.get("entry_type") != ENTRY_TYPE_SIMULATED
    }


@callback
def async_get_discoverable_light(hass: HomeAssistant, entity_id: str) -> er.RegistryEntry | None:
    entry = er.async_get(hass).async_get(entity_id)
    if entry is not None and entry.domain == LIGHT_DOMAIN and not entry.disabled and entry.platform != "group":
        return entry
    return None


@callback
def async_register_discovery(hass: HomeAssistant) -> None:
    """Listen once at integration setup, regardless of controller count."""

    # shortcut: only offer newly registered lights, add a backfill if existing lights should be suggested.
    @callback
    def _on_entity_created(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] != "create":
            return
        entity_id = event.data["entity_id"]
        if not entity_id.startswith(f"{LIGHT_DOMAIN}."):
            return
        light = async_get_discoverable_light(hass, entity_id)
        if light is not None and async_get_discovery_controllers(hass):
            discovery_flow.async_create_flow(
                hass, DOMAIN, context={"source": SOURCE_INTEGRATION_DISCOVERY}, data={"entity_registry_id": light.id}
            )

    @callback
    def _on_controller_changed(_change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain != DOMAIN or async_get_discovery_controllers(hass):
            return

        flow_manager = hass.config_entries.flow
        for flow in flow_manager.async_progress_by_handler(
            DOMAIN, match_context={"source": SOURCE_INTEGRATION_DISCOVERY}
        ):
            if not flow.get("context", {}).get("dismiss_protected"):
                flow_manager.async_abort(flow["flow_id"])

    hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, _on_entity_created)
    async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, _on_controller_changed)
