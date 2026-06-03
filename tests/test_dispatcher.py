from __future__ import annotations

import pytest

from custom_components.adaptive_lighting_redux.dispatcher import (
    ManualStateChanged,
    ManualTransition,
)


@pytest.mark.parametrize("transition", list(ManualTransition))
def test_manual_state_changed_carries_transition(
    transition: ManualTransition,
) -> None:
    event = ManualStateChanged(entity_id="light.kitchen", transition=transition)

    assert event.transition is transition
    assert hash(event)
