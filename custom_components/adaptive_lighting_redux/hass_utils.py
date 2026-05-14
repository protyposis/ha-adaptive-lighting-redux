from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable, Coroutine
from typing import Literal, Protocol

from homeassistant.core import (
    EntityServiceResponse,
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
)
from homeassistant.helpers.typing import VolSchemaType
from homeassistant.util.read_only_dict import ReadOnlyDict

_LOGGER = logging.getLogger(__name__)

type InterceptResult = Literal["pass", "suppress"]

INTERCEPT_PASS: InterceptResult = "pass"
INTERCEPT_SUPPRESS: InterceptResult = "suppress"

InterceptFunc = Callable[[ServiceCall, dict[str, object]], Awaitable[InterceptResult | None] | InterceptResult | None]

_ServiceFunc = Callable[
    [ServiceCall],
    Coroutine[object, object, ServiceResponse | EntityServiceResponse | None]
    | ServiceResponse
    | EntityServiceResponse
    | None,
]


class _HAServiceEntry(Protocol):
    class job:
        target: _ServiceFunc

    schema: VolSchemaType | None


def setup_service_call_interceptor(
    hass: HomeAssistant,
    domain: str,
    service: str,
    intercept_func: InterceptFunc,
) -> Callable[[], None]:
    """Wrap (domain, service) so intercept_func can mutate call.data before execution.

    Returns an unsubscribe callable that restores the original handler.
    """
    registered: dict[str, dict[str, _HAServiceEntry]] = hass.services._services  # type: ignore[attr-defined]
    domain_services = registered.get(domain)
    if domain_services is None or service not in domain_services:
        _LOGGER.warning(
            "setup_service_call_interceptor: %s.%s not registered, skipping",
            domain,
            service,
        )
        return lambda: None

    existing = domain_services[service]
    original_target: _ServiceFunc = existing.job.target
    original_schema: VolSchemaType | None = existing.schema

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
        data: dict[str, object] = dict(call.data)
        params = data.get("params")
        if isinstance(params, dict):
            data["params"] = dict(params)
        result = intercept_func(call, data)
        if asyncio.iscoroutine(result):
            result = await result
        if result == INTERCEPT_SUPPRESS:
            return
        call.data = ReadOnlyDict(data)
        await _invoke_original(call)

    hass.services.async_register(domain, service, _proxy, original_schema)

    def _unsubscribe() -> None:
        hass.services.async_register(domain, service, original_target, original_schema)

    return _unsubscribe
