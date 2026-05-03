# pyright: reportMissingImports=false
"""Light group expansion helpers."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.target import (
    TargetSelection,
    async_extract_referenced_entity_ids,
)


def is_light_group(hass: HomeAssistant, entity_id: str) -> bool:
    entry = er.async_get(hass).async_get(entity_id)
    return entry is not None and entry.domain == "light" and entry.platform == "group"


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
