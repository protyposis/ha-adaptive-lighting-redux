from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Literal

from astral import Observer
from homeassistant.core import HomeAssistant, ServiceCall

_LOGGER = logging.getLogger(__name__)


def get_solar_observer(hass: HomeAssistant) -> Observer:
    """Keep the sea-level geometry used by the lighting curves."""
    return Observer(hass.config.latitude, hass.config.longitude)


type InterceptResult = Literal["pass", "suppress"]

INTERCEPT_PASS: InterceptResult = "pass"
INTERCEPT_SUPPRESS: InterceptResult = "suppress"

InterceptFunc = Callable[
    [ServiceCall, Mapping[str, object]], Awaitable[InterceptResult | None] | InterceptResult | None
]


def setup_service_call_interceptor(
    hass: HomeAssistant,
    domain: str,
    service: str,
    intercept_func: InterceptFunc,
) -> Callable[[], None]:
    """Wrap (domain, service) so intercept_func can mutate call.data before execution.

    Returns an unsubscribe callable that restores the original handler.
    """
    domain_services = hass.services._services.get(domain)
    if domain_services is None or service not in domain_services:
        _LOGGER.debug(
            "setup_service_call_interceptor: %s.%s not registered, deferring",
            domain,
            service,
        )
        return lambda: None

    existing = domain_services[service]
    original_target = existing.job.target
    original_schema = existing.schema

    # Resolve sync-vs-async dispatch once at registration so the per-call
    # proxy avoids inspect.iscoroutinefunction on every service invocation.
    if inspect.iscoroutinefunction(original_target):
        _async_target = original_target

        async def _invoke_original(call: ServiceCall) -> None:
            await _async_target(call)
    else:
        _sync_target = original_target

        async def _invoke_original(call: ServiceCall) -> None:
            _sync_target(call)

    async def _proxy(call: ServiceCall) -> None:
        result = intercept_func(call, call.data)
        if inspect.isawaitable(result):
            result = await result
        if result == INTERCEPT_SUPPRESS:
            return
        await _invoke_original(call)

    hass.services.async_register(domain, service, _proxy, original_schema)

    def _unsubscribe() -> None:
        hass.services.async_register(domain, service, original_target, original_schema)

    return _unsubscribe
