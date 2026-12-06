from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Literal

from astral import Observer
from homeassistant.core import EntityServiceResponse, HomeAssistant, ServiceCall, ServiceResponse, async_noop, callback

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


@callback
def setup_service_call_interceptor(
    hass: HomeAssistant,
    domain: str,
    service: str,
    intercept_func: InterceptFunc,
) -> Callable[[], None]:
    """Wrap (domain, service) so intercept_func can mutate call.data before execution.

    Returns an unsubscribe callable that restores the original handler if still installed.
    """
    if (existing := hass.services.async_services_for_domain(domain).get(service)) is None:
        _LOGGER.debug(
            "setup_service_call_interceptor: %s.%s not registered, deferring",
            domain,
            service,
        )
        return async_noop

    original_target = existing.job.target
    original_schema = existing.schema
    supports_response = existing.supports_response
    active_interceptor: InterceptFunc | None = intercept_func

    # Resolve sync-vs-async dispatch once at registration so the per-call
    # proxy avoids inspect.iscoroutinefunction on every service invocation.
    if inspect.iscoroutinefunction(original_target):
        _async_target = original_target

        async def _invoke_original(call: ServiceCall) -> ServiceResponse | EntityServiceResponse | None:
            response: ServiceResponse | EntityServiceResponse | None = await _async_target(call)
            return response
    else:
        _sync_target = original_target

        async def _invoke_original(call: ServiceCall) -> ServiceResponse | EntityServiceResponse | None:
            response: ServiceResponse | EntityServiceResponse | None = _sync_target(call)
            return response

    async def _proxy(call: ServiceCall) -> ServiceResponse | EntityServiceResponse | None:
        if active_interceptor is not None:
            result = active_interceptor(call, call.data)
            if inspect.isawaitable(result):
                result = await result
            if result == INTERCEPT_SUPPRESS:
                return None
        return await _invoke_original(call)

    hass.services.async_register(domain, service, _proxy, original_schema, supports_response)

    @callback
    def _unsubscribe() -> None:
        nonlocal active_interceptor
        active_interceptor = None
        current = hass.services.async_services_for_domain(domain).get(service)
        if current is not None and current.job.target is _proxy:
            hass.services.async_register(domain, service, original_target, original_schema, supports_response)

    return _unsubscribe
