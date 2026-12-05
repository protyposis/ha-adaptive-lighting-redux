"""Integration tests: sleep-mode toggle cancels all in-flight workaround tasks."""

from __future__ import annotations

import asyncio
import logging
from unittest.mock import patch

import pytest
from astral import Observer
from homeassistant.components.demo.light import DemoLight
from homeassistant.components.light.const import ColorMode
from homeassistant.const import (
    ATTR_DOMAIN,
    ATTR_SERVICE,
    ATTR_SERVICE_DATA,
    EVENT_CALL_SERVICE,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import Context, Event, HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockConfigEntry,
    mock_state_change_event,
    setup_test_component_platform,
)

from custom_components.adaptive_lighting_redux.config_flow import CONTROLLER_SUBENTRY_TITLE
from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_CONTROLLER_NAME,
    CONF_DAYLIGHT_MAX,
    CONF_DAYLIGHT_MIN,
    CONF_EVENING_RAMP_MAX,
    CONF_EVENING_RAMP_MIN,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_MORNING_RAMP_MAX,
    CONF_MORNING_RAMP_MIN,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_EVENT,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_EVENT,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    CONF_WORKAROUND,
    DEFAULT_DAYLIGHT_MAX,
    DEFAULT_DAYLIGHT_MIN,
    DEFAULT_EVENING_RAMP_MAX,
    DEFAULT_EVENING_RAMP_MIN,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
    DEFAULT_MORNING_RAMP_MAX,
    DEFAULT_MORNING_RAMP_MIN,
    DEFAULT_OFFSET_MINUTES,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_SUNRISE_EVENT,
    DEFAULT_SUNSET_EVENT,
    DEFAULT_TRANSITION,
    DOMAIN,
    SUBENTRY_TYPE_CONTROLLER,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    WorkaroundType,
)
from custom_components.adaptive_lighting_redux.context import is_alx_context
from custom_components.adaptive_lighting_redux.dispatcher import (
    ManualStateChanged,
    ManualTransition,
)
from custom_components.adaptive_lighting_redux.managed_light import ManagedLight

from .test_setup import CONTROLLER_OPTIONS

_BARRIER_TIMEOUT_SECONDS = 5.0

_FULL_CONTROLLER_OPTIONS: dict[str, object] = {
    CONF_MIN_COLOR_TEMP: DEFAULT_MIN_COLOR_TEMP,
    CONF_MAX_COLOR_TEMP: DEFAULT_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS: DEFAULT_MIN_BRIGHTNESS,
    CONF_MAX_BRIGHTNESS: DEFAULT_MAX_BRIGHTNESS,
    CONF_SUNRISE_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES: DEFAULT_OFFSET_MINUTES,
    CONF_SLEEP_COLOR_TEMP: DEFAULT_SLEEP_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS: DEFAULT_SLEEP_BRIGHTNESS,
    CONF_TRANSITION: DEFAULT_TRANSITION,
    CONF_INTERVAL: DEFAULT_INTERVAL,
    CONF_ADAPT_MODE: AdaptMode.ADAPT_PARTIAL,
    CONF_SUNRISE_EVENT: DEFAULT_SUNRISE_EVENT.value,
    CONF_SUNSET_EVENT: DEFAULT_SUNSET_EVENT.value,
    CONF_DAYLIGHT_MIN: DEFAULT_DAYLIGHT_MIN.total_seconds() / 60,
    CONF_DAYLIGHT_MAX: DEFAULT_DAYLIGHT_MAX.total_seconds() / 60,
    CONF_MORNING_RAMP_MIN: DEFAULT_MORNING_RAMP_MIN.total_seconds() / 60,
    CONF_MORNING_RAMP_MAX: DEFAULT_MORNING_RAMP_MAX.total_seconds() / 60,
    CONF_EVENING_RAMP_MIN: DEFAULT_EVENING_RAMP_MIN.total_seconds() / 60,
    CONF_EVENING_RAMP_MAX: DEFAULT_EVENING_RAMP_MAX.total_seconds() / 60,
}


def _make_mock_location(latitude: float = 52.0, longitude: float = 4.0) -> Observer:
    return Observer(latitude, longitude)


async def _wait_for_barrier(event: asyncio.Event, label: str) -> None:
    try:
        await asyncio.wait_for(event.wait(), timeout=_BARRIER_TIMEOUT_SECONDS)
    except TimeoutError as exc:
        raise AssertionError(
            f"Timed out waiting for {label}; workaround sequence did not reach delay barrier."
        ) from exc


def _prepare_controlled_refresh(light: ManagedLight) -> None:
    light.reset_manual()
    light._last_applied_attrs = None
    light._transition_until = None


@pytest.fixture
def entry_with_two_workaround_lights(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Workaround Controller",
        data={CONF_CONTROLLER_NAME: "Workaround Controller"},
        options=CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_CONTROLLER,
                "title": CONTROLLER_SUBENTRY_TITLE,
                "data": {},
                "unique_id": None,
            },
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Light A",
                "data": {
                    CONF_LIGHT_ENTITY_ID: "light.workaround_a",
                    CONF_WORKAROUND: WorkaroundType.TRADFRI.value,
                },
                "unique_id": None,
            },
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Light B",
                "data": {
                    CONF_LIGHT_ENTITY_ID: "light.workaround_b",
                    CONF_WORKAROUND: WorkaroundType.TRADFRI.value,
                },
                "unique_id": None,
            },
        ],
    )
    entry.add_to_hass(hass)
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    with patch("custom_components.adaptive_lighting_redux.controller.get_solar_observer", side_effect=ValueError):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return f"switch.{entry.title.lower().replace(' ', '_')}_sleep_mode"


async def test_sleep_mode_cancels_all_inflight_workarounds(
    hass: HomeAssistant,
    entry_with_two_workaround_lights: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Toggling sleep mode cancels all in-flight workaround tasks for every managed light.

    After cancellation, new tasks with sleep-mode values must be issued and no
    'Task was destroyed but it is pending' warning must appear in the log.
    """
    sleep_eid = await _setup(hass, entry_with_two_workaround_lights)
    controller = hass.data[DOMAIN]["controllers"][entry_with_two_workaround_lights.entry_id]

    light_a = controller.get_light("light.workaround_a")
    light_b = controller.get_light("light.workaround_b")
    assert light_a is not None
    assert light_b is not None

    # Inject artificial long-running in-flight tasks on both lights to simulate
    # an ongoing workaround sequence that should be superseded by sleep-mode.
    async def _forever() -> None:
        await asyncio.sleep(3600)

    task_a: asyncio.Task[None] = hass.async_create_task(_forever(), name="al_inflight_a")
    task_b: asyncio.Task[None] = hass.async_create_task(_forever(), name="al_inflight_b")
    light_a.set_inflight_task(task_a)
    light_b.set_inflight_task(task_b)

    # Both tasks must be pending before we toggle sleep mode.
    assert not task_a.done(), "task_a should be pending before sleep-mode toggle"
    assert not task_b.done(), "task_b should be pending before sleep-mode toggle"

    # Toggle sleep mode on via the switch service call (mirrors real HA user action).
    await hass.services.async_call("switch", "turn_on", {"entity_id": sleep_eid}, blocking=True)
    await hass.async_block_till_done()

    # Both in-flight tasks must have been cancelled.
    assert task_a.done() and task_a.cancelled(), "task_a must be cancelled after sleep-mode toggle"
    assert task_b.done() and task_b.cancelled(), "task_b must be cancelled after sleep-mode toggle"

    # Sleep mode must now be active on both managed lights.
    assert light_a.sleep_mode is True, "light_a.sleep_mode must be True after toggle"
    assert light_b.sleep_mode is True, "light_b.sleep_mode must be True after toggle"

    # The async_refresh triggered by set_sleep_mode must have queued new adaptation
    # tasks — the inflight slot is either None (task completed quickly) or holds a
    # new task that is not the old cancelled one.
    assert light_a._inflight_task is not task_a, "light_a must not still hold the cancelled task as its inflight task"
    assert light_b._inflight_task is not task_b, "light_b must not still hold the cancelled task as its inflight task"

    # No "Task was destroyed but it is pending" warning — clean cancellation only.
    assert "Task was destroyed but it is pending" not in caplog.text, (
        "Cancellation must be clean; no destroyed-pending-task warnings allowed"
    )


async def test_async_unload_drains_inflight_tasks_no_pending_warning(
    hass: HomeAssistant,
    entry_with_two_workaround_lights: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Unloading while workaround sequences are mid-flight must not leak pending tasks.

    Specifically, Python's asyncio must not emit
    "Task was destroyed but it is pending" for any in-flight task that was
    running at unload time.
    """
    await _setup(hass, entry_with_two_workaround_lights)
    controller = hass.data[DOMAIN]["controllers"][entry_with_two_workaround_lights.entry_id]

    light_a = controller.get_light("light.workaround_a")
    light_b = controller.get_light("light.workaround_b")
    assert light_a is not None
    assert light_b is not None

    # Inject artificial long-running in-flight tasks on both lights to simulate
    # mid-sequence workaround state at unload time.
    async def _forever() -> None:
        await asyncio.sleep(3600)

    task_a: asyncio.Task[None] = hass.async_create_task(_forever(), name="al_inflight_unload_a")
    task_b: asyncio.Task[None] = hass.async_create_task(_forever(), name="al_inflight_unload_b")
    light_a.set_inflight_task(task_a)
    light_b.set_inflight_task(task_b)

    assert not task_a.done(), "task_a should be pending before unload"
    assert not task_b.done(), "task_b should be pending before unload"

    # Unload the config entry while both tasks are mid-flight.
    result = await hass.config_entries.async_unload(entry_with_two_workaround_lights.entry_id)
    await hass.async_block_till_done()

    assert result, "async_unload should return True"

    # Both tasks must have been properly cancelled/awaited — not leaked.
    assert task_a.done(), "task_a must be done (cancelled) after unload"
    assert task_b.done(), "task_b must be done (cancelled) after unload"

    # No "Task was destroyed but it is pending" warning in caplog.
    for record in caplog.records:
        assert "Task was destroyed but it is pending" not in record.message, (
            f"Leaked pending task detected in log: {record.message}"
        )


async def test_al_supersede_during_workaround(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    bulb = DemoLight(
        unique_id="supersede_z2m_bulb",
        device_name="Supersede Z2M Bulb",
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )
    setup_test_component_platform(hass, "light", [bulb])
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("light", "test", "supersede_z2m_bulb")
    assert entity_id is not None

    al_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Supersede Test Controller",
        data={CONF_CONTROLLER_NAME: "Supersede Test Controller"},
        options=_FULL_CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Supersede Z2M Bulb",
                "unique_id": None,
                "data": {
                    CONF_LIGHT_ENTITY_ID: entity_id,
                    CONF_WORKAROUND: WorkaroundType.TRADFRI_Z2M.value,
                },
            },
        ],
    )
    al_entry.add_to_hass(hass)

    mock_loc = _make_mock_location()
    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=mock_loc,
    ):
        await hass.config_entries.async_setup(al_entry.entry_id)
        await hass.async_block_till_done()

    controller = al_entry.runtime_data
    managed = controller.get_light(entity_id)
    assert managed is not None

    old_state = State(entity_id, STATE_OFF, attributes={"supported_color_modes": ["color_temp"]})
    new_state = State(
        entity_id,
        STATE_ON,
        attributes={
            "supported_color_modes": ["color_temp"],
            "brightness": 200,
            "color_temp_kelvin": 4000,
            "color_mode": "color_temp",
        },
    )
    hass.states.async_set(entity_id, STATE_ON, new_state.attributes)
    mock_state_change_event(hass, new_state, old_state)
    await hass.async_block_till_done()

    assert managed.is_on
    _prepare_controlled_refresh(managed)

    al_turn_on_calls: list[dict[str, object]] = []

    def _capture_turn_on(event: Event) -> None:
        data = event.data
        if data.get(ATTR_DOMAIN) != "light" or data.get(ATTR_SERVICE) != SERVICE_TURN_ON:
            return
        ctx_id = event.context.id if event.context is not None else ""
        if not is_alx_context(hass, ctx_id):
            return
        al_turn_on_calls.append(dict(data.get(ATTR_SERVICE_DATA, {})))

    hass.bus.async_listen("call_service", _capture_turn_on)

    sleep_call_count = 0
    sleep_entered = asyncio.Event()
    sleep_blocker: asyncio.Future[None] = hass.loop.create_future()

    async def _patched_sleep(_delay: float) -> None:
        nonlocal sleep_call_count
        sleep_call_count += 1
        if sleep_call_count == 1:
            sleep_entered.set()
            await sleep_blocker

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            return_value=mock_loc,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds._helpers._async_sleep",
            side_effect=_patched_sleep,
        ),
        patch.object(managed, "record_applied", wraps=managed.record_applied) as record_applied_mock,
        caplog.at_level(logging.WARNING),
    ):
        task_a = hass.async_create_task(
            controller.async_refresh([entity_id]),
            name="test_supersede_task_a",
        )

        await _wait_for_barrier(sleep_entered, "supersede refresh")

        inflight_a = managed._inflight_task
        assert inflight_a is not None, "A's inflight task must be registered at the barrier"
        assert not inflight_a.done(), "A's inflight task must still be pending at the barrier"

        await controller.async_refresh([entity_id])
        await hass.async_block_till_done()

    assert inflight_a.done(), "A's inflight task should be done after supersede"
    assert inflight_a.cancelled(), "A's inflight task should be cancelled by B's supersede"

    assert record_applied_mock.call_count == 1, "record_applied should be called exactly once (for B)"

    assert managed._inflight_task is None, "managed_light._inflight_task should be None after B completes"

    assert task_a.done(), "task_a should be done"
    assert not task_a.cancelled(), "task_a itself should not be cancelled"

    assert len(al_turn_on_calls) >= 1, f"Expected at least 1 AL turn_on call (from B), got {len(al_turn_on_calls)}"

    assert "Task was destroyed" not in caplog.text, f"Unexpected 'Task was destroyed' warning:\n{caplog.text}"


async def test_off_cancels_workaround_mid_sequence(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """OFF during a TRADFRI_Z2M apply_split sequence cancels remaining calls cleanly.

    TRADFRI_Z2M apply_split (refresh path) emits:
      call-1: turn_on(brightness, transition/2)
      asyncio.sleep(...)           <- barrier blocks here
      call-2: turn_on(color, transition/2)   <- must NOT fire after OFF

    The test confirms: after the OFF state fires, only call-1 was recorded as an
    AL-context service call, the inflight task is properly cancelled, and no
    'Task was destroyed but it is pending' warning appears.
    """
    bulb = DemoLight(
        unique_id="off_cancel_tradfri_z2m_bulb",
        device_name="Off Cancel Tradfri Z2M Bulb",
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )
    setup_test_component_platform(hass, "light", [bulb])
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("light", "test", "off_cancel_tradfri_z2m_bulb")
    assert entity_id is not None

    al_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Off Cancel Z2M Controller",
        data={CONF_CONTROLLER_NAME: "Off Cancel Z2M Controller"},
        options=_FULL_CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Off Cancel Tradfri Z2M Bulb",
                "unique_id": None,
                "data": {
                    CONF_LIGHT_ENTITY_ID: entity_id,
                    CONF_WORKAROUND: WorkaroundType.TRADFRI_Z2M.value,
                },
            },
        ],
    )
    al_entry.add_to_hass(hass)

    mock_loc = _make_mock_location()
    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=mock_loc,
    ):
        await hass.config_entries.async_setup(al_entry.entry_id)
        await hass.async_block_till_done()

    controller = al_entry.runtime_data
    managed = controller.get_light(entity_id)
    assert managed is not None

    old_state = State(
        entity_id,
        STATE_OFF,
        attributes={"supported_color_modes": ["color_temp"]},
    )
    new_state = State(
        entity_id,
        STATE_ON,
        attributes={
            "supported_color_modes": ["color_temp"],
            "brightness": 200,
            "color_temp_kelvin": 4000,
            "color_mode": "color_temp",
        },
    )
    hass.states.async_set(entity_id, STATE_ON, new_state.attributes)
    mock_state_change_event(hass, new_state, old_state)
    await hass.async_block_till_done()

    assert managed.is_on

    _prepare_controlled_refresh(managed)

    al_turn_on_calls: list[dict[str, object]] = []

    def _capture_turn_on(event: Event) -> None:
        data = event.data
        if data.get(ATTR_DOMAIN) != "light" or data.get(ATTR_SERVICE) != SERVICE_TURN_ON:
            return
        ctx_id = event.context.id if event.context is not None else ""
        if not is_alx_context(hass, ctx_id):
            return
        al_turn_on_calls.append(dict(data.get(ATTR_SERVICE_DATA, {})))

    hass.bus.async_listen("call_service", _capture_turn_on)

    sleep_blocker: asyncio.Future[None] = hass.loop.create_future()
    sleep_entered = asyncio.Event()

    async def _blocking_sleep(_delay: float) -> None:
        if _delay == 0.0:
            return  # pass through HA's internal asyncio.sleep(0) calls
        sleep_entered.set()
        await sleep_blocker

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            return_value=mock_loc,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds._helpers._async_sleep",
            side_effect=_blocking_sleep,
        ),
        caplog.at_level(logging.WARNING),
    ):
        hass.async_create_task(
            controller.async_refresh([entity_id]),
            name="test_off_cancel_al_refresh",
        )

        await _wait_for_barrier(sleep_entered, "off cancellation refresh")

        inflight = managed._inflight_task
        assert inflight is not None, "Inflight task must exist while sleeping"
        assert not inflight.done(), "Inflight task must be pending at the barrier"

        hass.states.async_set(entity_id, "off", {})
        await hass.async_block_till_done()

    assert len(al_turn_on_calls) == 1, (
        f"Expected 1 AL turn_on call before OFF cancellation, got {len(al_turn_on_calls)}: {al_turn_on_calls}"
    )
    assert inflight.done(), "Inflight task must be done after OFF event"
    assert inflight.cancelled(), "Inflight task must be in cancelled state"
    assert "Task was destroyed but it is pending" not in caplog.text, (
        f"Unexpected 'Task was destroyed' warning:\n{caplog.text}"
    )


async def test_external_manual_turn_on_cancels_workaround(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    bulb = DemoLight(
        unique_id="ext_manual_cancel_bulb",
        device_name="Ext Manual Cancel Bulb",
        state=False,
        supported_color_modes={ColorMode.COLOR_TEMP},
    )
    setup_test_component_platform(hass, "light", [bulb])
    await async_setup_component(hass, "light", {"light": {"platform": "test"}})
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("light", "test", "ext_manual_cancel_bulb")
    assert entity_id is not None

    al_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Ext Manual Cancel Controller",
        data={CONF_CONTROLLER_NAME: "Ext Manual Cancel Controller"},
        options=_FULL_CONTROLLER_OPTIONS,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": "Ext Manual Cancel Bulb",
                "unique_id": None,
                "data": {
                    CONF_LIGHT_ENTITY_ID: entity_id,
                    CONF_WORKAROUND: WorkaroundType.TRADFRI_Z2M.value,
                },
            }
        ],
    )
    al_entry.add_to_hass(hass)

    mock_loc = _make_mock_location()
    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=mock_loc,
    ):
        await hass.config_entries.async_setup(al_entry.entry_id)
        await hass.async_block_till_done()

    controller = al_entry.runtime_data
    managed = controller.get_light(entity_id)
    assert managed is not None

    old_state = State(
        entity_id,
        STATE_OFF,
        attributes={"supported_color_modes": ["color_temp"]},
    )
    new_state = State(
        entity_id,
        STATE_ON,
        attributes={
            "supported_color_modes": ["color_temp"],
            "brightness": 200,
            "color_temp_kelvin": 4000,
            "color_mode": "color_temp",
        },
    )
    hass.states.async_set(entity_id, STATE_ON, new_state.attributes)
    mock_state_change_event(hass, new_state, old_state)
    await hass.async_block_till_done()

    assert managed.is_on

    _prepare_controlled_refresh(managed)

    manual_events: list[ManualStateChanged] = []
    controller.dispatcher.subscribe(ManualStateChanged, manual_events.append)

    sleep_blocker: asyncio.Future[None] = hass.loop.create_future()
    sleep_entered = asyncio.Event()

    async def _blocking_sleep(delay: float) -> None:
        if delay == 0.0:
            return  # pass through HA's internal asyncio.sleep(0) calls
        sleep_entered.set()
        await sleep_blocker

    with (
        patch(
            "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
            return_value=mock_loc,
        ),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds._helpers._async_sleep",
            side_effect=_blocking_sleep,
        ),
        caplog.at_level(logging.WARNING),
    ):
        hass.async_create_task(
            controller.async_refresh([entity_id]),
            name="test_ext_manual_al_refresh",
        )

        await _wait_for_barrier(sleep_entered, "external manual cancellation refresh")

        assert managed._inflight_task is not None
        assert not managed._inflight_task.done()

        plain_context = Context()
        hass.bus.fire(
            EVENT_CALL_SERVICE,
            {
                ATTR_DOMAIN: "light",
                ATTR_SERVICE: SERVICE_TURN_ON,
                ATTR_SERVICE_DATA: {"entity_id": entity_id, "brightness": 100},
            },
            context=plain_context,
        )
        for _ in range(20):
            await asyncio.sleep(0)

        await hass.async_block_till_done()

    assert managed._inflight_task is None

    activated = [e for e in manual_events if e.transition is ManualTransition.ACTIVATED and e.entity_id == entity_id]
    assert len(activated) >= 1, f"expected ManualStateChanged(ACTIVATED) for {entity_id}, got: {manual_events}"

    assert "Task was destroyed but it is pending!" not in caplog.text
