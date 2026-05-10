from __future__ import annotations

import logging

import pytest

from custom_components.adaptive_lighting_redux.const import (
    DEFAULT_ADAPT_MODE,
    AdaptMode,
    coerce_adapt_mode,
    coerce_override_adapt_mode,
)


@pytest.mark.parametrize("value", list(AdaptMode))
def test_coerce_adapt_mode_passes_enum_through(value: AdaptMode) -> None:
    assert coerce_adapt_mode(value) is value


@pytest.mark.parametrize("value", [m.value for m in AdaptMode])
def test_coerce_adapt_mode_accepts_known_string(value: str) -> None:
    assert coerce_adapt_mode(value) == AdaptMode(value)


def test_coerce_adapt_mode_unknown_string_falls_back_with_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="custom_components.adaptive_lighting_redux.const"):
        result = coerce_adapt_mode("adapt_unspecified")
    assert result is DEFAULT_ADAPT_MODE
    assert "adapt_unspecified" in caplog.text


def test_coerce_adapt_mode_none_returns_default_silently(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="custom_components.adaptive_lighting_redux.const"):
        result = coerce_adapt_mode(None)
    assert result is DEFAULT_ADAPT_MODE
    assert caplog.text == ""


def test_coerce_adapt_mode_custom_default() -> None:
    assert coerce_adapt_mode("nonsense", default=AdaptMode.ADAPT_NONE) is AdaptMode.ADAPT_NONE


@pytest.mark.parametrize("value", [None, "controller"])
def test_coerce_override_adapt_mode_returns_none_for_sentinels(value: object) -> None:
    assert coerce_override_adapt_mode(value) is None


@pytest.mark.parametrize("value", list(AdaptMode))
def test_coerce_override_adapt_mode_passes_enum_through(value: AdaptMode) -> None:
    assert coerce_override_adapt_mode(value) is value
