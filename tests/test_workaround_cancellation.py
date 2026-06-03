from __future__ import annotations

import asyncio
from typing import cast

import pytest

from custom_components.adaptive_lighting_redux.light_workarounds._helpers import (
    _HassLike,
    apply_split,
    apply_three_call_sequence,
)


class RecordingServices:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.call_events = [asyncio.Event() for _ in range(3)]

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
async def test_apply_three_call_sequence_cancelled_during_first_sleep_one_call() -> None:
    services = RecordingServices()
    hass = cast(_HassLike, FakeHass(services))
    task = asyncio.create_task(apply_three_call_sequence(hass, "light.test", _service_data()))

    await services.call_events[0].wait()
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    # Known limitation: light is left at 1% brightness (precursor value) when cancelled during
    # first sleep — this is documented behavior, not a bug.
    assert len(services.calls) == 1
    assert services.calls[0] == {
        "domain": "light",
        "service": "turn_on",
        "data": {"entity_id": "light.test", "transition": 0, "brightness": 1},
        "blocking": False,
    }


@pytest.mark.asyncio
async def test_apply_three_call_sequence_cancelled_during_second_sleep_two_calls() -> None:
    services = RecordingServices()
    hass = cast(_HassLike, FakeHass(services))
    task = asyncio.create_task(apply_three_call_sequence(hass, "light.test", _service_data()))

    await services.call_events[1].wait()
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert len(services.calls) == 2
    assert services.calls[0] == {
        "domain": "light",
        "service": "turn_on",
        "data": {"entity_id": "light.test", "transition": 0, "brightness": 1},
        "blocking": False,
    }
    assert services.calls[1] == {
        "domain": "light",
        "service": "turn_on",
        "data": {
            "entity_id": "light.test",
            "transition": 0,
            "color_temp_kelvin": 4000,
        },
        "blocking": False,
    }


@pytest.mark.asyncio
async def test_apply_three_call_sequence_runs_to_completion() -> None:
    services = RecordingServices()
    hass = cast(_HassLike, FakeHass(services))

    await apply_three_call_sequence(hass, "light.test", _service_data())

    assert len(services.calls) == 3
    assert services.calls[0] == {
        "domain": "light",
        "service": "turn_on",
        "data": {"entity_id": "light.test", "transition": 0, "brightness": 1},
        "blocking": False,
    }
    assert services.calls[1] == {
        "domain": "light",
        "service": "turn_on",
        "data": {
            "entity_id": "light.test",
            "transition": 0,
            "color_temp_kelvin": 4000,
        },
        "blocking": False,
    }
    assert services.calls[2] == {
        "domain": "light",
        "service": "turn_on",
        "data": {
            "entity_id": "light.test",
            "brightness_pct": 75,
            "transition": 3.5,
        },
        "blocking": False,
    }
