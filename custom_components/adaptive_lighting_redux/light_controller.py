"""
LightController: sends adapted light.turn_on calls to lights.

This is the only module that makes actual hass.services.async_call calls
for light control. Everything else is pure computation.
"""

from __future__ import annotations

import logging

from homeassistant.core import Context, HomeAssistant

from .adaptation_engine import AdaptationDecision
from .const import AL_CONTEXT_ID_PREFIX, DOMAIN, WorkaroundType
from .workarounds import NoWorkaround, WorkaroundPlugin, _HassLike, _ServicesLike, get_workaround

_LOGGER = logging.getLogger(__name__)


def _make_al_context(
    hass: HomeAssistant,
    *,
    user_id: str | None = None,
    parent_id: str | None = None,
) -> Context:
    """Create a unique HA Context with an AL-prefixed ID."""
    store = hass.data.setdefault(DOMAIN, {})
    counter = int(store.get("al_context_counter", 0)) + 1
    store["al_context_counter"] = counter
    return Context(user_id=user_id, parent_id=parent_id, id=f"{AL_CONTEXT_ID_PREFIX}{counter:08d}")


class LightController:
    """
    Sends light.turn_on calls for AdaptationDecisions.

    Each call uses a dedicated AL Context so ManualControlTracker
    can identify it as an AL-originated call (not a user action).
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._workarounds: dict[str, WorkaroundPlugin] = {}

    def set_workaround(self, entity_id: str, workaround_type: WorkaroundType, **kwargs: object) -> None:
        """Register a workaround plugin for a specific entity."""
        self._workarounds[entity_id] = get_workaround(workaround_type, **kwargs)

    def remove_workaround(self, entity_id: str) -> None:
        """Remove workaround for an entity (e.g. when subentry deleted)."""
        self._workarounds.pop(entity_id, None)

    def get_workaround_type(self, entity_id: str) -> WorkaroundType:
        plugin = self._workarounds.get(entity_id)
        return plugin.workaround_type if plugin is not None else WorkaroundType.NONE

    async def async_apply(self, decision: AdaptationDecision) -> None:
        if not decision.has_changes:
            return

        entity_id = decision.entity_id
        service_data = decision.service_data
        context = _make_al_context(self._hass)

        workaround = self._workarounds.get(entity_id) or NoWorkaround()

        _LOGGER.debug(
            "Applying adaptation to %s: %s (context=%s)",
            entity_id,
            service_data,
            context.id,
        )

        await self._apply_refresh_with_context(workaround, entity_id, service_data, context)

    async def async_apply_turn_on_with_patch(
        self,
        entity_id: str,
        patch: dict[str, object],
        *,
        transition: int,
        was_off: bool,
        parent_context: Context | None = None,
    ) -> None:
        service_data = dict(patch)
        service_data["transition"] = transition
        workaround = self._workarounds.get(entity_id) or NoWorkaround()
        context = _make_al_context(
            self._hass,
            user_id=parent_context.user_id if parent_context is not None else None,
            parent_id=parent_context.id if parent_context is not None else None,
        )
        if was_off:
            await self._apply_initial_with_context(workaround, entity_id, service_data, context)
        else:
            await self._apply_refresh_with_context(workaround, entity_id, service_data, context)

    async def async_fire_toggle(self, entity_id: str) -> None:
        """Fire light.toggle for a single leaf with an AL context."""
        await self._hass.services.async_call(
            "light",
            "toggle",
            {"entity_id": entity_id},
            blocking=False,
            context=_make_al_context(self._hass),
        )

    async def _apply_refresh_with_context(
        self,
        workaround: WorkaroundPlugin,
        entity_id: str,
        service_data: dict[str, object],
        context: Context,
    ) -> None:
        hass_proxy: _HassLike = _HassContextProxy(self._hass, context)
        await workaround.async_apply_refresh(hass_proxy, entity_id, service_data)

    async def _apply_initial_with_context(
        self,
        workaround: WorkaroundPlugin,
        entity_id: str,
        service_data: dict[str, object],
        context: Context,
    ) -> None:
        hass_proxy: _HassLike = _HassContextProxy(self._hass, context)
        await workaround.async_apply_initial(hass_proxy, entity_id, service_data)


class _HassContextProxy:
    """
    Minimal proxy that injects context into hass.services.async_call.

    Avoids monkey-patching hass. Only wraps the services.async_call path.
    """

    def __init__(self, hass: HomeAssistant, context: Context) -> None:
        self._hass = hass
        self._context = context
        self.services: _ServicesLike = _ServicesProxy(hass, context)

    def __getattr__(self, name: str) -> object:
        return getattr(self._hass, name)


class _ServicesProxy:
    def __init__(self, hass: HomeAssistant, context: Context) -> None:
        self._hass = hass
        self._context = context

    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, object] | None = None,
        *,
        blocking: bool = False,
    ) -> None:
        await self._hass.services.async_call(
            domain,
            service,
            service_data or {},
            blocking=blocking,
            context=self._context,
        )
