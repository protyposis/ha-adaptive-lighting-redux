from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .simulated_light import SimulatedConfigEntry
from .simulated_light import async_setup_entry as _setup_entry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SimulatedConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    await _setup_entry(hass, entry, async_add_entities)
