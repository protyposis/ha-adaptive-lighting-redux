from __future__ import annotations

from collections import OrderedDict
from types import SimpleNamespace
from typing import cast

import pytest
from homeassistant.core import Context, HomeAssistant

from custom_components.adaptive_lighting_redux.const import DOMAIN
from custom_components.adaptive_lighting_redux.context import (
    _CONTEXT_GRACE_SECONDS,
    _CONTEXT_TRACKER_KEY,
    consume_intercepted_turn_on,
    is_alx_context,
    make_alx_context,
    track_intercepted_turn_on,
)

_ULID_LEN = 26
_ULID_ALPHABET = set("0123456789ABCDEFGHJKMNPQRSTVWXYZ")


def _make_hass() -> HomeAssistant:
    return cast(HomeAssistant, SimpleNamespace(data={}))


def _tracker(hass: HomeAssistant) -> OrderedDict[str, float]:
    return cast(OrderedDict[str, float], hass.data[DOMAIN][_CONTEXT_TRACKER_KEY])


def test_make_alx_context_produces_valid_ulid() -> None:
    hass = _make_hass()
    ctx = make_alx_context(hass)
    assert ctx.id is not None
    assert len(ctx.id) == _ULID_LEN
    assert set(ctx.id).issubset(_ULID_ALPHABET)


def test_make_alx_context_registers_id_in_tracker() -> None:
    hass = _make_hass()
    ctx = make_alx_context(hass)
    assert ctx.id in _tracker(hass)


def test_is_alx_context_recognises_freshly_issued_id() -> None:
    hass = _make_hass()
    ctx = make_alx_context(hass)
    assert is_alx_context(hass, ctx.id) is True


def test_is_alx_context_rejects_unknown_id() -> None:
    hass = _make_hass()
    make_alx_context(hass)
    assert is_alx_context(hass, "01ARZ3NDEKTSV4RRFFQ69G5FAV") is False


def test_intercepted_turn_on_is_scoped_to_call_and_light() -> None:
    hass = _make_hass()
    ctx = Context()
    entity_id = "light.test"
    track_intercepted_turn_on(hass, ctx.id, entity_id)

    assert not is_alx_context(hass, ctx.id)
    assert not consume_intercepted_turn_on(hass, ctx.id, "light.other")
    assert not consume_intercepted_turn_on(hass, Context().id, entity_id)
    assert consume_intercepted_turn_on(hass, ctx.id, entity_id)
    assert not consume_intercepted_turn_on(hass, ctx.id, entity_id)


def test_is_alx_context_rejects_empty_and_none() -> None:
    hass = _make_hass()
    assert is_alx_context(hass, "") is False
    assert is_alx_context(hass, None) is False


def test_is_alx_context_rejects_legacy_prefix_format() -> None:
    hass = _make_hass()
    assert is_alx_context(hass, "adaptive_lighting_redux_00000001") is False


def test_make_alx_context_propagates_user_and_parent() -> None:
    hass = _make_hass()
    ctx = make_alx_context(hass, user_id="user-1", parent_id="parent-1")
    assert ctx.user_id == "user-1"
    assert ctx.parent_id == "parent-1"


def test_each_call_produces_unique_id() -> None:
    hass = _make_hass()
    ids = {make_alx_context(hass).id for _ in range(100)}
    assert len(ids) == 100


def test_high_volume_300_lights_no_eviction_within_grace_window() -> None:
    hass = _make_hass()
    ids = [make_alx_context(hass).id for _ in range(300)]
    for ctx_id in ids:
        assert is_alx_context(hass, ctx_id) is True
    assert len(_tracker(hass)) == 300


def test_expired_ids_are_evicted(monkeypatch: pytest.MonkeyPatch) -> None:
    hass = _make_hass()
    fake_now = [1000.0]

    def fake_monotonic() -> float:
        return fake_now[0]

    monkeypatch.setattr("custom_components.adaptive_lighting_redux.context.monotonic", fake_monotonic)

    old_ctx = make_alx_context(hass)
    fake_now[0] += _CONTEXT_GRACE_SECONDS + 1.0
    new_ctx = make_alx_context(hass)

    assert is_alx_context(hass, old_ctx.id) is False
    assert is_alx_context(hass, new_ctx.id) is True
    assert old_ctx.id not in _tracker(hass)
