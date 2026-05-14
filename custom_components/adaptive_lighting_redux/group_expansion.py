"""Light group expansion helpers."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping

from homeassistant.const import (
    ATTR_AREA_ID,
    ATTR_DEVICE_ID,
    ATTR_ENTITY_ID,
    ATTR_FLOOR_ID,
    ATTR_LABEL_ID,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import EVENT_ENTITY_REGISTRY_UPDATED
from homeassistant.helpers.target import (
    TargetSelection,
    async_extract_referenced_entity_ids,
)

_LIGHT_GROUP_CACHE_KEY = "_alx_light_group_cache"
_LIGHT_GROUP_LISTENER_KEY = "_alx_light_group_cache_listener"
_NON_ENTITY_TARGET_KEYS = frozenset({ATTR_AREA_ID, ATTR_DEVICE_ID, ATTR_LABEL_ID, ATTR_FLOOR_ID})


def _get_group_cache(hass: HomeAssistant) -> dict[str, bool]:
    cache = hass.data.get(_LIGHT_GROUP_CACHE_KEY)
    if isinstance(cache, dict):
        return cache
    cache = {}
    hass.data[_LIGHT_GROUP_CACHE_KEY] = cache
    _ensure_group_cache_listener(hass)
    return cache


@callback
def _ensure_group_cache_listener(hass: HomeAssistant) -> None:
    if hass.data.get(_LIGHT_GROUP_LISTENER_KEY) is not None:
        return

    bus = getattr(hass, "bus", None)
    if bus is None or not hasattr(bus, "async_listen"):
        return

    @callback
    def _on_registry_updated(_event: object) -> None:
        hass.data[_LIGHT_GROUP_CACHE_KEY] = {}

    hass.data[_LIGHT_GROUP_LISTENER_KEY] = bus.async_listen(str(EVENT_ENTITY_REGISTRY_UPDATED), _on_registry_updated)


def is_light_group(hass: HomeAssistant, entity_id: str) -> bool:
    cache = _get_group_cache(hass)
    cached = cache.get(entity_id)
    if cached is not None:
        return cached
    entry = er.async_get(hass).async_get(entity_id)
    result = entry is not None and entry.domain == "light" and entry.platform == "group"
    cache[entity_id] = result
    return result


def expand_light_groups(hass: HomeAssistant, entity_ids: Iterable[str]) -> list[str]:
    result: list[str] = []
    queue = deque(entity_ids)
    seen: set[str] = set()

    while queue:
        entity_id = queue.popleft()
        if entity_id in seen:
            continue
        seen.add(entity_id)

        if is_light_group(hass, entity_id):
            state = hass.states.get(entity_id)
            if state is None:
                continue

            members = state.attributes.get(ATTR_ENTITY_ID, [])
            if isinstance(members, str):
                members = [members]

            for member in members:
                if member not in seen:
                    queue.append(member)
            continue

        result.append(entity_id)

    return result


def extract_target_entity_ids(hass: HomeAssistant, call_data: Mapping[str, object]) -> list[str]:
    raw_entity_id = call_data.get(ATTR_ENTITY_ID)
    if raw_entity_id is not None and not _NON_ENTITY_TARGET_KEYS.intersection(call_data):
        if isinstance(raw_entity_id, str):
            entity_ids: list[str] = [raw_entity_id] if raw_entity_id.startswith("light.") else []
        elif isinstance(raw_entity_id, (list, tuple)):
            entity_ids = sorted(eid for eid in raw_entity_id if isinstance(eid, str) and eid.startswith("light."))
        else:
            entity_ids = []
        if entity_ids:
            return expand_light_groups(hass, entity_ids)

    selected = async_extract_referenced_entity_ids(
        hass,
        TargetSelection(dict(call_data)),
        expand_group=True,
    )
    entity_ids = sorted(
        entity_id
        for entity_id in selected.referenced | selected.indirectly_referenced
        if entity_id.startswith("light.")
    )
    return expand_light_groups(hass, entity_ids)
