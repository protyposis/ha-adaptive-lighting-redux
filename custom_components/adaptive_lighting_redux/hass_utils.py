# pyright: reportMissingImports=false, reportPrivateUsage=false
from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util.read_only_dict import ReadOnlyDict

_LOGGER = logging.getLogger(__name__)

InterceptFunc = Callable[[ServiceCall, dict[str, Any]], Awaitable[None] | None]


def setup_service_call_interceptor(
    hass: HomeAssistant,
    domain: str,
    service: str,
    intercept_func: InterceptFunc,
) -> Callable[[], None]:
    """Wrap (domain, service) so intercept_func can mutate call.data before execution.

    Returns an unsubscribe callable that restores the original handler.
    """
    registered: dict[str, dict[str, Any]] = hass.services._services  # type: ignore[attr-defined]
    domain_services = registered.get(domain)
    if domain_services is None or service not in domain_services:
        _LOGGER.warning(
            "setup_service_call_interceptor: %s.%s not registered, skipping",
            domain,
            service,
        )
        return lambda: None

    existing = domain_services[service]
    original_target: Any = existing.job.target
    original_schema = existing.schema

    async def _proxy(call: ServiceCall) -> None:
        data: dict[str, Any] = dict(call.data)
        if "params" in data:
            data["params"] = dict(data["params"])
        result = intercept_func(call, data)
        if asyncio.iscoroutine(result):
            await result
        call.data = ReadOnlyDict(data)
        if inspect.iscoroutinefunction(original_target):
            await original_target(call)
        else:
            original_target(call)

    hass.services.async_register(domain, service, _proxy, original_schema)

    def _unsubscribe() -> None:
        hass.services.async_register(domain, service, original_target, original_schema)

    return _unsubscribe
