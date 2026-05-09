"""
Area-aware color-temperature clamping.

Pure logic in ``compute_room_kelvin_intersection`` and
``RoomClampCalculator``. The thin HA-coupled helper ``effective_area_id``
mirrors the pattern in ``config_flow._friendly_title``: entity registry
``area_id`` first, device registry ``area_id`` as fallback.

Used by the controller when ``CONF_ROOM_COLOR_NORMALIZATION`` is enabled
to keep sibling lights in the same room visually consistent.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

if TYPE_CHECKING:
    from collections.abc import Iterable

    from homeassistant.core import HomeAssistant

    from .capability_checker import LightCapabilities

_LOGGER = logging.getLogger(__name__)


def effective_area_id(hass: HomeAssistant, entity_id: str) -> str | None:
    """Resolve the room of a light: entity area, falling back to its device area."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None:
        return None
    if entry.area_id is not None:
        return entry.area_id
    if entry.device_id is None:
        return None
    device = dr.async_get(hass).async_get(entry.device_id)
    return device.area_id if device else None


def compute_room_kelvin_intersection(
    capabilities: Iterable[LightCapabilities],
) -> tuple[int, int] | None:
    """
    Intersect the kelvin ranges of CT-capable siblings.

    Lights without both ``min_color_temp_kelvin`` and ``max_color_temp_kelvin``
    are ignored (treated as not contributing a constraint). Returns ``None``
    if no light contributes a range, or if the intersection is empty.
    """
    lo: int | None = None
    hi: int | None = None
    for cap in capabilities:
        cap_lo = cap.min_color_temp_kelvin
        cap_hi = cap.max_color_temp_kelvin
        if cap_lo is None or cap_hi is None:
            continue
        if cap_lo > cap_hi:
            cap_lo, cap_hi = cap_hi, cap_lo
        lo = cap_lo if lo is None else max(lo, cap_lo)
        hi = cap_hi if hi is None else min(hi, cap_hi)
    if lo is None or hi is None or lo > hi:
        return None
    return (lo, hi)


@dataclass
class RoomClampCalculator:
    """
    Per-controller cache of room → (min_k, max_k) intersections.

    Call ``invalidate()`` whenever the registries, attached lights, or
    capability cache change. ``clamp_for_light()`` returns ``None`` when
    the light has no resolvable room, when the room has only one
    CT-capable light, or when the intersection is empty (logged once
    per room).
    """

    _room_clamp: dict[str, tuple[int, int] | None] = field(default_factory=dict)
    _empty_warned: set[str] = field(default_factory=set)
    _light_room: dict[str, str | None] = field(default_factory=dict)

    def invalidate(self) -> None:
        self._room_clamp.clear()
        self._empty_warned.clear()
        self._light_room.clear()

    def clamp_for_light(
        self,
        hass: HomeAssistant,
        entity_id: str,
        attached_entity_ids: Iterable[str],
        capability_lookup: dict[str, LightCapabilities],
    ) -> tuple[int, int] | None:
        room = self._room_for(hass, entity_id)
        if room is None:
            return None

        if room in self._room_clamp:
            return self._room_clamp[room]

        siblings = [
            capability_lookup[eid]
            for eid in attached_entity_ids
            if eid in capability_lookup and self._room_for(hass, eid) == room
        ]
        ct_siblings = [c for c in siblings if c.supports_color_temp]
        if len(ct_siblings) < 2:
            self._room_clamp[room] = None
            return None

        clamp = compute_room_kelvin_intersection(ct_siblings)
        if clamp is None and room not in self._empty_warned:
            _LOGGER.warning(
                "Room %s has no overlapping color-temperature range across its lights; "
                "room color normalization disabled for this room",
                room,
            )
            self._empty_warned.add(room)
        self._room_clamp[room] = clamp
        return clamp

    def _room_for(self, hass: HomeAssistant, entity_id: str) -> str | None:
        if entity_id not in self._light_room:
            self._light_room[entity_id] = effective_area_id(hass, entity_id)
        return self._light_room[entity_id]
