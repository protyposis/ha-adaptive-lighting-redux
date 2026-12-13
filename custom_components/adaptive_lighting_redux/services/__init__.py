"""Register Adaptive Lighting actions."""

from homeassistant.core import HomeAssistant

from ..const import DOMAIN, SERVICE_SET_MANUAL_CONTROL
from .set_manual_control import async_register_set_manual_control
from .set_schedule import async_register_set_schedule


async def async_register_services(hass: HomeAssistant) -> None:
    """Register domain services. Safe to call multiple times."""
    if hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL):
        return

    store = hass.data.setdefault(DOMAIN, {})
    async_register_set_manual_control(hass, store)
    async_register_set_schedule(hass, store)
