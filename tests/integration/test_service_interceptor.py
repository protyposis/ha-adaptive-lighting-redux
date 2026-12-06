from __future__ import annotations

from collections.abc import Mapping
from inspect import isawaitable

from homeassistant.core import HomeAssistant, ServiceCall

from custom_components.adaptive_lighting_redux.hass_utils import setup_service_call_interceptor


async def test_unloading_interceptor_preserves_later_wrapper(hass: HomeAssistant) -> None:
    calls: list[str] = []

    async def device_handler(call: ServiceCall) -> None:
        calls.append("device")

    def redux_handler(call: ServiceCall, data: Mapping[str, object]) -> None:
        calls.append("redux")

    hass.services.async_register("light", "turn_on", device_handler)
    remove_redux = setup_service_call_interceptor(hass, "light", "turn_on", redux_handler)
    redux = hass.services.async_services_for_domain("light")["turn_on"]

    async def later_wrapper(call: ServiceCall) -> None:
        calls.append("later")
        result = redux.job.target(call)
        assert isawaitable(result)
        await result

    hass.services.async_register("light", "turn_on", later_wrapper)
    await hass.services.async_call("light", "turn_on", blocking=True)
    assert calls == ["later", "redux", "device"]

    calls.clear()
    remove_redux()
    await hass.services.async_call("light", "turn_on", blocking=True)
    assert calls == ["later", "device"]

    hass.services.async_remove("light", "turn_on")
    remove_redux()
    assert not hass.services.has_service("light", "turn_on")
