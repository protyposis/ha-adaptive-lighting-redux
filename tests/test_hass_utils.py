# _FakeHass and the _Call Protocol intentionally diverge from HomeAssistant and
# ServiceCall: this file exercises the interceptor wrapper against a minimal
# service registry, deliberately bypassing the real HA service
# registry. Migrating to the real `hass` fixture would defeat the purpose of the
# test. See AGENTS.md.
from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Protocol

from homeassistant.core import SupportsResponse

from custom_components.adaptive_lighting_redux.hass_utils import (
    INTERCEPT_PASS,
    INTERCEPT_SUPPRESS,
    setup_service_call_interceptor,
)


class _Call(Protocol):
    data: dict[str, object]


class _ServiceEntry:
    def __init__(self, target: Callable[[_Call], None]) -> None:
        self.job = SimpleNamespace(target=target)
        self.schema: object | None = None
        self.supports_response = SupportsResponse.NONE


class _FakeServices:
    def __init__(self, original_target: Callable[[_Call], None]) -> None:
        self._services = {"light": {"turn_on": _ServiceEntry(original_target)}}

    def async_services_for_domain(self, domain: str) -> dict[str, _ServiceEntry]:
        return self._services.get(domain, {}).copy()

    def async_register(
        self,
        domain: str,
        service: str,
        target: Callable[[_Call], None],
        schema: object | None,
        supports_response: SupportsResponse,
    ) -> None:
        self._services.setdefault(domain, {})[service] = _ServiceEntry(target)
        self._services[domain][service].schema = schema
        self._services[domain][service].supports_response = supports_response


class _FakeHass:
    def __init__(self, original_target: Callable[[_Call], None]) -> None:
        self.services = _FakeServices(original_target)


async def test_interceptor_returning_suppress_does_not_call_original_target() -> None:
    called: list[dict[str, object]] = []

    def original_target(call: _Call) -> None:
        called.append(dict(call.data))

    hass = _FakeHass(original_target)

    def intercept(_call: _Call, data: dict[str, object]) -> object | None:
        data["foo"] = "bar"
        return INTERCEPT_SUPPRESS

    setup_service_call_interceptor(hass, "light", "turn_on", intercept)
    proxy = hass.services._services["light"]["turn_on"].job.target

    call = SimpleNamespace(data={"entity_id": "light.test"})

    await proxy(call)

    assert called == []


async def test_interceptor_returning_pass_calls_original_target_with_mutated_data() -> None:
    called: list[dict[str, object]] = []

    def original_target(call: _Call) -> None:
        called.append(dict(call.data))

    hass = _FakeHass(original_target)

    def intercept(_call: _Call, data: dict[str, object]) -> object | None:
        data["foo"] = "bar"
        return INTERCEPT_PASS

    setup_service_call_interceptor(hass, "light", "turn_on", intercept)
    proxy = hass.services._services["light"]["turn_on"].job.target

    call = SimpleNamespace(data={"entity_id": "light.test"})

    await proxy(call)

    assert called == [{"entity_id": "light.test", "foo": "bar"}]


async def test_interceptor_returning_pass_preserves_original_data_object() -> None:
    seen_data: list[dict[str, object]] = []

    def original_target(call: _Call) -> None:
        seen_data.append(call.data)

    hass = _FakeHass(original_target)

    def intercept(call: _Call, data: dict[str, object]) -> object | None:
        assert data is call.data
        return INTERCEPT_PASS

    setup_service_call_interceptor(hass, "light", "turn_on", intercept)
    proxy = hass.services._services["light"]["turn_on"].job.target

    original_data = {"entity_id": "light.foreign", "params": {"brightness": 10}}
    call = SimpleNamespace(data=original_data)

    await proxy(call)

    assert seen_data == [original_data]
    assert call.data is original_data


async def test_interceptor_returning_none_calls_original_target_with_mutated_data() -> None:
    called: list[dict[str, object]] = []

    def original_target(call: _Call) -> None:
        called.append(dict(call.data))

    hass = _FakeHass(original_target)

    def intercept(_call: _Call, data: dict[str, object]) -> object | None:
        data["foo"] = "bar"
        return None

    setup_service_call_interceptor(hass, "light", "turn_on", intercept)
    proxy = hass.services._services["light"]["turn_on"].job.target

    call = SimpleNamespace(data={"entity_id": "light.test"})

    await proxy(call)

    assert called == [{"entity_id": "light.test", "foo": "bar"}]


async def test_interceptor_async_function_supported_for_suppress_and_pass() -> None:
    suppress_called: list[dict[str, object]] = []

    def suppress_original_target(call: _Call) -> None:
        suppress_called.append(dict(call.data))

    suppress_hass = _FakeHass(suppress_original_target)

    async def suppress_intercept(_call: _Call, data: dict[str, object]) -> object | None:
        data["foo"] = "bar"
        return INTERCEPT_SUPPRESS

    setup_service_call_interceptor(suppress_hass, "light", "turn_on", suppress_intercept)
    suppress_proxy = suppress_hass.services._services["light"]["turn_on"].job.target

    suppress_call = SimpleNamespace(data={"entity_id": "light.test"})
    await suppress_proxy(suppress_call)

    pass_called: list[dict[str, object]] = []

    def pass_original_target(call: _Call) -> None:
        pass_called.append(dict(call.data))

    pass_hass = _FakeHass(pass_original_target)

    async def pass_intercept(_call: _Call, data: dict[str, object]) -> object | None:
        data["foo"] = "bar"
        return INTERCEPT_PASS

    setup_service_call_interceptor(pass_hass, "light", "turn_on", pass_intercept)
    pass_proxy = pass_hass.services._services["light"]["turn_on"].job.target

    pass_call = SimpleNamespace(data={"entity_id": "light.test"})
    await pass_proxy(pass_call)

    assert suppress_called == []
    assert pass_called == [{"entity_id": "light.test", "foo": "bar"}]
