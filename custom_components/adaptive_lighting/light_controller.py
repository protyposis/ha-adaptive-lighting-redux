"""
LightController: sends adapted light.turn_on calls to lights.

This is the only module that makes actual hass.services.async_call calls
for light control. Everything else is pure computation.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import Context, HomeAssistant

from .adaptation_engine import AdaptationDecision
from .const import AL_CONTEXT_ID_PREFIX, WorkaroundType
from .workarounds import WorkaroundPlugin, get_workaround

_LOGGER = logging.getLogger(__name__)

_context_counter = 0


def _make_al_context() -> Context:
    """Create a unique HA Context with an AL-prefixed ID."""
    global _context_counter
    _context_counter += 1
    return Context(id=f"{AL_CONTEXT_ID_PREFIX}{_context_counter:08d}")


class LightController:
    """
    Sends light.turn_on calls for AdaptationDecisions.

    Each call uses a dedicated AL Context so ManualControlTracker
    can identify it as an AL-originated call (not a user action).
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._workarounds: dict[str, WorkaroundPlugin] = {}

    def set_workaround(self, entity_id: str, workaround_type: WorkaroundType, **kwargs: Any) -> None:
        """Register a workaround plugin for a specific entity."""
        self._workarounds[entity_id] = get_workaround(workaround_type, **kwargs)

    def remove_workaround(self, entity_id: str) -> None:
        """Remove workaround for an entity (e.g. when subentry deleted)."""
        self._workarounds.pop(entity_id, None)

    async def async_apply(self, decision: AdaptationDecision) -> None:
        """
        Apply an adaptation decision to a light.

        Uses the registered workaround (or default NoWorkaround) for the entity.
        All calls use an AL context so they don't trigger manual control detection.
        """
        if not decision.has_changes:
            return

        entity_id = decision.entity_id
        service_data = decision.service_data
        context = _make_al_context()

        workaround = self._workarounds.get(entity_id)
        if workaround is None:
            from .workarounds import NoWorkaround  # noqa: PLC0415

            workaround = NoWorkaround()

        _LOGGER.debug(
            "Applying adaptation to %s: %s (context=%s)",
            entity_id,
            service_data,
            context.id,
        )

        await self._apply_with_context(workaround, entity_id, service_data, context)

    async def _apply_with_context(
        self,
        workaround: WorkaroundPlugin,
        entity_id: str,
        service_data: dict[str, Any],
        context: Context,
    ) -> None:
        """Apply via workaround, injecting the AL context."""
        hass_proxy = _HassContextProxy(self._hass, context)
        await workaround.async_apply(hass_proxy, entity_id, service_data)


class _HassContextProxy:
    """
    Minimal proxy that injects context into hass.services.async_call.

    Avoids monkey-patching hass. Only wraps the services.async_call path.
    """

    def __init__(self, hass: HomeAssistant, context: Context) -> None:
        self._hass = hass
        self._context = context
        self.services = _ServicesProxy(hass, context)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._hass, name)


class _ServicesProxy:
    def __init__(self, hass: HomeAssistant, context: Context) -> None:
        self._hass = hass
        self._context = context

    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, Any] | None = None,
        *,
        blocking: bool = False,
        **kwargs: Any,
    ) -> None:
        await self._hass.services.async_call(
            domain,
            service,
            service_data or {},
            blocking=blocking,
            context=self._context,
            **kwargs,
        )
