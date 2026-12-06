from __future__ import annotations

import pytest

from custom_components.adaptive_lighting_redux.const import WorkaroundType
from custom_components.adaptive_lighting_redux.light_workarounds import (
    NoWorkaround,
    TradfriWorkaround,
    TradfriZ2MWorkaround,
    _coerce_transition,
    get_workaround,
)


def test_get_workaround_none() -> None:
    plugin = get_workaround(WorkaroundType.NONE)
    assert isinstance(plugin, NoWorkaround)


def test_get_workaround_tradfri() -> None:
    plugin = get_workaround(WorkaroundType.TRADFRI)
    assert isinstance(plugin, TradfriWorkaround)


def test_get_workaround_tradfri_z2m() -> None:
    plugin = get_workaround(WorkaroundType.TRADFRI_Z2M)
    assert isinstance(plugin, TradfriZ2MWorkaround)


def test_coerce_transition_bool_returns_zero() -> None:
    assert _coerce_transition(True) == 0
    assert _coerce_transition(False) == 0


def test_coerce_transition_float_passthrough() -> None:
    assert _coerce_transition(4.9) == pytest.approx(4.9)
    assert _coerce_transition(0.0) == 0


def test_coerce_transition_none_returns_zero() -> None:
    assert _coerce_transition(None) == 0


def test_get_workaround_with_kwargs_passes_them() -> None:
    plugin = get_workaround(WorkaroundType.TRADFRI_Z2M, split_delay_ms=99)
    assert isinstance(plugin, TradfriZ2MWorkaround)
    assert plugin._split_delay_ms == 99
