from __future__ import annotations

import asyncio
from typing import cast

import pytest

from custom_components.adaptive_lighting_redux.light_workarounds._helpers import (
    _HassLike,
    apply_split,
    apply_two_step_turn_on,
)


class RecordingServices:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.call_events = [asyncio.Event() for _ in range(2)]

    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, object] | None = None,
        *,
        blocking: bool = False,
    ) -> None:
        self.calls.append(
            {
                "domain": domain,
                "service": service,
                "data": dict(service_data or {}),
                "blocking": blocking,
            }
        )
        call_index = len(self.calls) - 1
        if call_index < len(self.call_events):
            self.call_events[call_index].set()


class FakeHass:
    def __init__(self, services: RecordingServices) -> None:
        self.services = services


def _service_data() -> dict[str, object]:
    return {
        "brightness_pct": 75,
        "color_temp_kelvin": 4000,
        "transition": 3.5,
    }


def _split_service_data() -> dict[str, object]:
    return {
        "brightness_pct": 75,
        "color_temp_kelvin": 4000,
        "transition": 4.0,
    }


@pytest.mark.asyncio
async def test_apply_split_cancellation_skips_second_call() -> None:
    services = RecordingServices()
    hass = cast(_HassLike, FakeHass(services))
    task = asyncio.create_task(apply_split(hass, "light.test", _split_service_data()))

    await services.call_events[0].wait()
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert len(services.calls) == 1
    assert services.calls[0] == {
        "domain": "light",
        "service": "turn_on",
        "data": {
            "entity_id": "light.test",
            "brightness_pct": 75,
            "transition": 2.0,
        },
        "blocking": False,
    }


@pytest.mark.asyncio
async def test_apply_split_runs_to_completion() -> None:
    services = RecordingServices()
    hass = cast(_HassLike, FakeHass(services))

    await apply_split(hass, "light.test", _split_service_data())

    assert len(services.calls) == 2
    assert services.calls[0] == {
        "domain": "light",
        "service": "turn_on",
        "data": {
            "entity_id": "light.test",
            "brightness_pct": 75,
            "transition": 2.0,
        },
        "blocking": False,
    }
    assert services.calls[1] == {
        "domain": "light",
        "service": "turn_on",
        "data": {
            "entity_id": "light.test",
            "color_temp_kelvin": 4000,
            "transition": 2.0,
        },
        "blocking": False,
    }


@pytest.mark.asyncio
async def test_apply_two_step_turn_on_cancelled_during_sleep_one_call() -> None:
    services = RecordingServices()
    hass = cast(_HassLike, FakeHass(services))
    task = asyncio.create_task(apply_two_step_turn_on(hass, "light.test", _service_data()))

    await services.call_events[0].wait()
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    # Known limitation: light is left at 1% brightness (precursor snap) when
    # cancelled during the split-delay sleep — documented behavior, not a bug.
    assert len(services.calls) == 1
    assert services.calls[0] == {
        "domain": "light",
        "service": "turn_on",
        "data": {
            "entity_id": "light.test",
            "transition": 0,
            "brightness": 1,
            "color_temp_kelvin": 4000,
        },
        "blocking": False,
    }


@pytest.mark.asyncio
async def test_apply_two_step_turn_on_runs_to_completion() -> None:
    services = RecordingServices()
    hass = cast(_HassLike, FakeHass(services))

    await apply_two_step_turn_on(hass, "light.test", _service_data())

    assert len(services.calls) == 2
    assert services.calls[0] == {
        "domain": "light",
        "service": "turn_on",
        "data": {
            "entity_id": "light.test",
            "transition": 0,
            "brightness": 1,
            "color_temp_kelvin": 4000,
        },
        "blocking": False,
    }
    assert services.calls[1] == {
        "domain": "light",
        "service": "turn_on",
        "data": {
            "entity_id": "light.test",
            "brightness_pct": 75,
            "transition": 3.5,
        },
        "blocking": False,
    }


@pytest.mark.asyncio
async def test_two_step_turn_on_does_not_split_a_color_only_command() -> None:
    services = RecordingServices()
    hass = cast(_HassLike, FakeHass(services))

    await apply_two_step_turn_on(hass, "light.test", {"color_temp_kelvin": 4000, "transition": 2})

    assert services.calls == [
        {
            "domain": "light",
            "service": "turn_on",
            "data": {"entity_id": "light.test", "color_temp_kelvin": 4000, "transition": 2},
            "blocking": False,
        },
    ]
