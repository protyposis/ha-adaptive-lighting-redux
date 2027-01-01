"""Register Adaptive Lighting actions."""

from homeassistant.core import HomeAssistant

from ..const import DOMAIN, SERVICE_SET_MANUAL_CONTROL
from .preview import async_register_preview
from .set_intensity import async_register_set_intensity
from .set_manual_control import async_register_set_manual_control
from .set_schedule import async_register_set_schedule


async def async_register_services(hass: HomeAssistant, *, debug_preview: bool = False) -> None:
    """Register domain services. Safe to call multiple times."""
    store = hass.data.setdefault(DOMAIN, {})
    await async_register_preview(hass, store, debug_preview=debug_preview)
    if hass.services.has_service(DOMAIN, SERVICE_SET_MANUAL_CONTROL):
        return

    async_register_set_intensity(hass, store)
    async_register_set_manual_control(hass, store)
    async_register_set_schedule(hass, store)
