from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from threading import get_ident
from unittest.mock import patch

import pytest
from astral import Observer
from freezegun import freeze_time
from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_BRIGHTNESS_STEP, ATTR_COLOR_TEMP_KELVIN, LightEntity
from homeassistant.components.light.const import ColorMode, LightEntityFeature
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_ENTITIES,
    CONF_NAME,
    CONF_PLATFORM,
    CONF_UNIQUE_ID,
    EVENT_CALL_SERVICE,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, setup_test_component_platform

from custom_components.adaptive_lighting_redux.const import (
    CONF_ADAPT_MODE,
    CONF_CONTROLLER_NAME,
    CONF_INTERVAL,
    CONF_LIGHT_ENTITY_ID,
    CONF_MAX_BRIGHTNESS,
    CONF_MAX_COLOR_TEMP,
    CONF_MIN_BRIGHTNESS,
    CONF_MIN_COLOR_TEMP,
    CONF_SLEEP_BRIGHTNESS,
    CONF_SLEEP_COLOR_TEMP,
    CONF_SUNRISE_OFFSET_MINUTES,
    CONF_SUNSET_OFFSET_MINUTES,
    CONF_TRANSITION,
    CONF_TURN_ON_TRANSITION,
    DEFAULT_INTERVAL,
    DEFAULT_MAX_BRIGHTNESS,
    DEFAULT_MAX_COLOR_TEMP,
    DEFAULT_MIN_BRIGHTNESS,
    DEFAULT_MIN_COLOR_TEMP,
    DEFAULT_OFFSET_MINUTES,
    DEFAULT_SLEEP_BRIGHTNESS,
    DEFAULT_SLEEP_COLOR_TEMP,
    DEFAULT_TRANSITION,
    DOMAIN,
    SERVICE_PREVIEW,
    SERVICE_SET_MANUAL_CONTROL,
    SUBENTRY_TYPE_LIGHT,
    AdaptMode,
    WorkaroundType,
)
from custom_components.adaptive_lighting_redux.controller import Controller
from custom_components.adaptive_lighting_redux.dispatcher import ManualTransition
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues

_BASE_CONTROLLER_OPTIONS: dict[str, object] = {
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
}


class RecordingLight(LightEntity):
    _attr_should_poll = False

    def __init__(self, entity_id: str, *, is_on: bool = False) -> None:
        self.entity_id = entity_id
        self._attr_unique_id = entity_id.replace(".", "_")
        self._attr_name = entity_id.removeprefix("light.").replace("_", " ").title()
        self._attr_supported_color_modes = {ColorMode.COLOR_TEMP}
        self._attr_color_mode = ColorMode.COLOR_TEMP
        self._attr_is_on = is_on
        self._attr_brightness = 0 if not is_on else 180
        self._attr_color_temp_kelvin = 4000
        self.turn_on_calls: list[dict[str, object]] = []
        self.turn_off_calls: list[dict[str, object]] = []

    async def async_turn_on(self, **kwargs: object) -> None:
        call = dict(kwargs)
        self.turn_on_calls.append(call)
        self._attr_is_on = True
        brightness = call.get(ATTR_BRIGHTNESS)
        if isinstance(brightness, int):
            self._attr_brightness = brightness
        elif self._attr_brightness in (None, 0):
            self._attr_brightness = 255
        color_temp = call.get(ATTR_COLOR_TEMP_KELVIN)
        if isinstance(color_temp, int):
            self._attr_color_temp_kelvin = color_temp
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: object) -> None:
        self.turn_off_calls.append(dict(kwargs))
        self._attr_is_on = False
        self.async_write_ha_state()


def _controller_entry(
    hass: HomeAssistant,
    *,
    title: str,
    options: dict[str, object],
    entity_ids: list[str],
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=title,
        data={CONF_CONTROLLER_NAME: title},
        options=options,
        subentries_data=[
            {
                "subentry_type": SUBENTRY_TYPE_LIGHT,
                "title": entity_id,
                "unique_id": None,
                "data": {CONF_LIGHT_ENTITY_ID: entity_id},
            }
            for entity_id in entity_ids
        ],
    )
    entry.add_to_hass(hass)
    return entry


def _mock_location() -> Observer:
    return Observer(52.0, 4.0)


async def _setup_lights_and_groups(
    hass: HomeAssistant,
    lights: list[RecordingLight],
    groups: list[dict[str, object]],
) -> None:
    setup_test_component_platform(hass, "light", lights)
    config: list[dict[str, object]] = [{CONF_PLATFORM: "test"}, *groups]
    assert await async_setup_component(hass, "light", {"light": config})
    await hass.async_block_till_done()


async def _setup_entries(hass: HomeAssistant, entries: list[MockConfigEntry]) -> None:
    with patch(
        "custom_components.adaptive_lighting_redux.controller.get_solar_observer",
        return_value=_mock_location(),
    ):
        for entry in entries:
            if entry.state is ConfigEntryState.NOT_LOADED:
                await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def _expected_turn_on_patch(entry: MockConfigEntry, entity_id: str) -> dict[str, object]:
    patch_data = await entry.runtime_data.async_compute_adaptive_patch(entity_id)
    assert patch_data is not None
    return dict(patch_data)


def _assert_turn_on_payload(light: RecordingLight, expected: dict[str, object]) -> None:
    assert light.turn_on_calls == [expected]


def _group_config(name: str, unique_id: str, members: list[str]) -> dict[str, object]:
    return {
        CONF_PLATFORM: "group",
        CONF_NAME: name,
        CONF_UNIQUE_ID: unique_id,
        CONF_ENTITIES: members,
    }


async def test_preview_replaces_preview_on_another_controller(hass: HomeAssistant) -> None:
    first = RecordingLight("light.preview_first")
    second = RecordingLight("light.preview_second")
    await _setup_lights_and_groups(hass, [first, second], [])
    entries = [
        _controller_entry(hass, title=light.entity_id, options=_BASE_CONTROLLER_OPTIONS, entity_ids=[light.entity_id])
        for light in (first, second)
    ]
    await _setup_entries(hass, entries)

    first_controller, second_controller = (entry.runtime_data for entry in entries)
    await hass.services.async_call(DOMAIN, SERVICE_PREVIEW, {"controller_id": entries[0].entry_id}, blocking=True)
    assert first_controller._preview_frame_for(first.entity_id) is not None

    await hass.services.async_call(DOMAIN, SERVICE_PREVIEW, {"controller_id": entries[1].entry_id}, blocking=True)
    assert first_controller._preview_frame_for(first.entity_id) is None
    assert second_controller._preview_frame_for(second.entity_id) is not None


@pytest.mark.parametrize(("service", "target_group"), [("turn_on", True), ("turn_on", False), ("toggle", True)])
async def test_preview_group_turn_on_shares_the_curve_sample(
    hass: HomeAssistant, service: str, target_group: bool
) -> None:
    with freeze_time("2026-06-21 12:00:00", real_asyncio=True):
        await hass.config.async_set_time_zone("UTC")
        first = RecordingLight("light.preview_a")
        second = RecordingLight("light.preview_b")
        targets = [first.entity_id, second.entity_id]
        await _setup_lights_and_groups(
            hass, [first, second], [_group_config("Preview Group", "preview_group", targets)]
        )
        entry = _controller_entry(hass, title="Preview", options=_BASE_CONTROLLER_OPTIONS, entity_ids=targets)
        await _setup_entries(hass, [entry])
        controller = entry.runtime_data
        managed = controller.get_light(second.entity_id)
        assert managed is not None
        managed.overrides = replace(managed.overrides, max_brightness=50)

        with (
            patch(
                "custom_components.adaptive_lighting_redux.controller.get_solar_observer", return_value=_mock_location()
            ),
            patch.object(
                controller,
                "_async_compute_shared_adaptive_values",
                wraps=controller._async_compute_shared_adaptive_values,
            ) as compute,
        ):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_PREVIEW,
                {"entity_id": targets, "date": "2027-06-21", "start_time": "12:00"},
                blocking=True,
            )
            compute.assert_not_awaited()
            await hass.services.async_call(
                "light", service, {"entity_id": "light.preview_group" if target_group else targets}, blocking=True
            )
            await hass.async_block_till_done()
            compute.assert_awaited_once()

        brightness = first.turn_on_calls[0][ATTR_BRIGHTNESS]
        assert isinstance(brightness, int) and brightness > 200
        assert second.turn_on_calls[0][ATTR_BRIGHTNESS] == 128


async def test_cross_controller_group_turn_on_fires_per_child_with_per_controller_params(
    hass: HomeAssistant,
) -> None:
    bulb_a1 = RecordingLight("light.bulb_a1")
    bulb_a2 = RecordingLight("light.bulb_a2")
    bulb_b1 = RecordingLight("light.bulb_b1")
    await _setup_lights_and_groups(
        hass,
        [bulb_a1, bulb_a2, bulb_b1],
        [_group_config("Mixed Group", "mixed_group", ["light.bulb_a1", "light.bulb_a2", "light.bulb_b1"])],
    )

    entry_a = _controller_entry(
        hass,
        title="Controller A",
        options={
            **_BASE_CONTROLLER_OPTIONS,
            CONF_MIN_BRIGHTNESS: 10,
            CONF_MAX_BRIGHTNESS: 20,
            CONF_MIN_COLOR_TEMP: 2200,
            CONF_MAX_COLOR_TEMP: 3200,
        },
        entity_ids=["light.bulb_a1", "light.bulb_a2"],
    )
    entry_b = _controller_entry(
        hass,
        title="Controller B",
        options={
            **_BASE_CONTROLLER_OPTIONS,
            CONF_MIN_BRIGHTNESS: 80,
            CONF_MAX_BRIGHTNESS: 100,
            CONF_MIN_COLOR_TEMP: 5000,
            CONF_MAX_COLOR_TEMP: 6500,
        },
        entity_ids=["light.bulb_b1"],
    )
    await _setup_entries(hass, [entry_a, entry_b])

    expected_a1 = await _expected_turn_on_patch(entry_a, "light.bulb_a1")
    expected_a2 = await _expected_turn_on_patch(entry_a, "light.bulb_a2")
    expected_b1 = await _expected_turn_on_patch(entry_b, "light.bulb_b1")

    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.mixed_group"},
        blocking=True,
    )
    await hass.async_block_till_done()

    _assert_turn_on_payload(bulb_a1, expected_a1)
    _assert_turn_on_payload(bulb_a2, expected_a2)
    _assert_turn_on_payload(bulb_b1, expected_b1)
    assert expected_a1 != expected_b1


@pytest.mark.parametrize(("switch_kind", "service"), [("controller", "turn_on"), ("light", "toggle")])
async def test_group_turn_on_passes_disabled_light_through(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture, switch_kind: str, service: str
) -> None:
    disabled = RecordingLight("light.disabled")
    enabled = RecordingLight("light.enabled")
    disabled._attr_supported_features = LightEntityFeature.TRANSITION
    enabled._attr_supported_features = LightEntityFeature.TRANSITION
    await _setup_lights_and_groups(
        hass,
        [disabled, enabled],
        [_group_config("Mixed Group", "mixed_group", [disabled.entity_id, enabled.entity_id])],
    )
    disabled_entry = _controller_entry(
        hass,
        title="Disabled Controller",
        options={**_BASE_CONTROLLER_OPTIONS, CONF_TURN_ON_TRANSITION: 5},
        entity_ids=[disabled.entity_id],
    )
    enabled_entry = _controller_entry(
        hass,
        title="Enabled Controller",
        options={**_BASE_CONTROLLER_OPTIONS, CONF_TURN_ON_TRANSITION: 0.5},
        entity_ids=[enabled.entity_id],
    )
    await _setup_entries(hass, [disabled_entry, enabled_entry])
    owner_id = disabled_entry.entry_id if switch_kind == "controller" else next(iter(disabled_entry.subentries))
    switch_id = er.async_get(hass).async_get_entity_id("switch", DOMAIN, f"{owner_id}_{switch_kind}")
    assert switch_id is not None
    await hass.services.async_call("switch", "turn_off", {"entity_id": switch_id}, blocking=True)
    expected = await _expected_turn_on_patch(enabled_entry, enabled.entity_id)

    with caplog.at_level("DEBUG", logger="custom_components.adaptive_lighting_redux.interceptor"):
        await hass.services.async_call("light", service, {"entity_id": "light.mixed_group"}, blocking=True)
        await hass.async_block_till_done()

    _assert_turn_on_payload(disabled, {})
    _assert_turn_on_payload(enabled, {**expected, "transition": 0.5})
    assert "light.disabled passing through unchanged (adaptation disabled)" in caplog.text
    assert "rewriting turn-on for light.enabled (multi-target was_off=True patch=" in caplog.text
    assert "transition=0.5 source=configured" in caplog.text


async def test_group_toggle_splits_off_and_on_children_correctly(hass: HomeAssistant) -> None:
    on_leaf = RecordingLight("light.on_leaf", is_on=True)
    off_leaf = RecordingLight("light.off_leaf", is_on=False)
    await _setup_lights_and_groups(
        hass,
        [on_leaf, off_leaf],
        [_group_config("Toggle Group", "toggle_group", ["light.on_leaf", "light.off_leaf"])],
    )

    entry = _controller_entry(
        hass,
        title="Toggle Controller",
        options=dict(_BASE_CONTROLLER_OPTIONS),
        entity_ids=["light.on_leaf", "light.off_leaf"],
    )
    await _setup_entries(hass, [entry])

    expected_off_leaf = await _expected_turn_on_patch(entry, "light.off_leaf")

    await hass.services.async_call(
        "light",
        "toggle",
        {"entity_id": "light.toggle_group"},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert on_leaf.turn_on_calls == []
    assert on_leaf.turn_off_calls == [{}]
    _assert_turn_on_payload(off_leaf, expected_off_leaf)
    assert off_leaf.turn_off_calls == []
    on_state = hass.states.get("light.on_leaf")
    off_state = hass.states.get("light.off_leaf")
    assert on_state is not None
    assert off_state is not None
    assert on_state.state == STATE_OFF
    assert off_state.state == STATE_ON


async def test_user_supplied_brightness_in_group_call_marks_each_child_manual(hass: HomeAssistant) -> None:
    bulb_a = RecordingLight("light.manual_a")
    bulb_b = RecordingLight("light.manual_b")
    await _setup_lights_and_groups(
        hass,
        [bulb_a, bulb_b],
        [_group_config("Manual Group", "manual_group", ["light.manual_a", "light.manual_b"])],
    )

    entry = _controller_entry(
        hass,
        title="Manual Controller",
        options=dict(_BASE_CONTROLLER_OPTIONS),
        entity_ids=["light.manual_a", "light.manual_b"],
    )
    await _setup_entries(hass, [entry])

    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.manual_group", "brightness": 77},
        blocking=True,
    )
    await hass.async_block_till_done()

    controller = entry.runtime_data
    light_a = controller.get_light("light.manual_a")
    light_b = controller.get_light("light.manual_b")
    assert light_a is not None
    assert light_b is not None
    assert light_a.manual.brightness_manual is True
    assert light_b.manual.brightness_manual is True
    assert light_a.manual.color_manual is False
    assert light_b.manual.color_manual is False
    assert bulb_a.turn_on_calls[0][ATTR_BRIGHTNESS] == 77
    assert bulb_b.turn_on_calls[0][ATTR_BRIGHTNESS] == 77
    assert ATTR_COLOR_TEMP_KELVIN in bulb_a.turn_on_calls[0]
    assert ATTR_COLOR_TEMP_KELVIN in bulb_b.turn_on_calls[0]

    bulb_a.turn_on_calls.clear()
    bulb_b.turn_on_calls.clear()

    await controller.async_refresh(["light.manual_a", "light.manual_b"])
    await hass.async_block_till_done()

    assert bulb_a.turn_on_calls == []
    assert bulb_b.turn_on_calls == []


@pytest.mark.parametrize(
    ("adjusted_attr", "values", "adaptive_attr", "adaptive_value"),
    [
        (ATTR_BRIGHTNESS, (100, 110, 120, 130), ATTR_COLOR_TEMP_KELVIN, 3700),
        (ATTR_COLOR_TEMP_KELVIN, (3100, 3200, 3300, 3400), ATTR_BRIGHTNESS, 150),
    ],
)
async def test_adjustment_keeps_one_service_call_when_adaptation_is_unchanged(
    hass: HomeAssistant,
    adjusted_attr: str,
    values: tuple[int, int, int, int],
    adaptive_attr: str,
    adaptive_value: int,
) -> None:
    bulb_a = RecordingLight("light.adjustment_a", is_on=True)
    bulb_b = RecordingLight("light.adjustment_b", is_on=True)
    entity_ids = [bulb_a.entity_id, bulb_b.entity_id]
    await _setup_lights_and_groups(
        hass, [bulb_a, bulb_b], [_group_config("Adjustment Group", "adjustment_group", entity_ids)]
    )
    entry = _controller_entry(hass, title="Adjustment", options=dict(_BASE_CONTROLLER_OPTIONS), entity_ids=entity_ids)
    await _setup_entries(hass, [entry])
    controller: Controller = entry.runtime_data
    loop_thread = get_ident()
    manual = controller.handle_manual_service_call_for_entity
    service_targets: list[object] = []
    manual_threads: list[int] = []

    def record_manual(
        entity_id: str, *, context_id: str, has_brightness: bool, has_color: bool
    ) -> ManualTransition | None:
        manual_threads.append(get_ident())
        return manual(entity_id, context_id=context_id, has_brightness=has_brightness, has_color=has_color)

    @callback
    def record(event: Event) -> None:
        if event.data["domain"] == "light" and event.data["service"] == "turn_on":
            service_targets.append(event.data["service_data"]["entity_id"])

    unsubscribe = hass.bus.async_listen(EVENT_CALL_SERVICE, record)
    try:
        with (
            patch.object(
                controller, "async_compute_adaptive_patch", return_value={adaptive_attr: adaptive_value}
            ) as adaptive_patch,
            patch.object(controller, "handle_manual_service_call_for_entity", side_effect=record_manual),
        ):

            async def adjust(target: str | list[str], attrs: dict[str, int]) -> None:
                await hass.services.async_call("light", "turn_on", {"entity_id": target, **attrs}, blocking=True)
                await hass.async_block_till_done()

            first, second, third, fourth = values
            await adjust(entity_ids, {adjusted_attr: first})
            assert service_targets == [entity_ids, *entity_ids]
            for bulb in (bulb_a, bulb_b):
                assert bulb.turn_on_calls[-1][adaptive_attr] == adaptive_value
                bulb.turn_on_calls.clear()
            service_targets.clear()
            manual_threads.clear()

            await adjust(entity_ids, {adjusted_attr: second})
            await adjust("light.adjustment_group", {adjusted_attr: third})
            assert service_targets == [entity_ids, "light.adjustment_group"]
            assert manual_threads == [loop_thread] * 4
            for bulb in (bulb_a, bulb_b):
                assert bulb.turn_on_calls == [{adjusted_attr: second}, {adjusted_attr: third}]
                light = controller.get_light(bulb.entity_id)
                assert light is not None
                assert light.manual.brightness_manual == (adjusted_attr == ATTR_BRIGHTNESS)
                assert light.manual.color_manual == (adjusted_attr == ATTR_COLOR_TEMP_KELVIN)

            adaptive_patch.return_value = {adjusted_attr: third}
            service_targets.clear()
            await adjust(entity_ids, {adjusted_attr: fourth})
            assert service_targets == [entity_ids, *entity_ids]
            assert all(bulb.turn_on_calls[-1][adjusted_attr] == third for bulb in (bulb_a, bulb_b))

            adaptive_patch.return_value = None
            service_targets.clear()
            await adjust(entity_ids, {ATTR_BRIGHTNESS: 150, ATTR_COLOR_TEMP_KELVIN: 3800})
            for entity_id in entity_ids:
                light = controller.get_light(entity_id)
                assert light is not None
                assert light.manual.brightness_manual and light.manual.color_manual
                light.reset_manual()
            await adjust(entity_ids, {ATTR_BRIGHTNESS_STEP: 10})
            assert service_targets == [entity_ids, entity_ids]
            for bulb in (bulb_a, bulb_b):
                assert bulb.turn_on_calls[-1] == {ATTR_BRIGHTNESS: 160}
                light = controller.get_light(bulb.entity_id)
                assert light is not None
                assert light.manual.brightness_manual and not light.manual.color_manual
    finally:
        unsubscribe()


async def test_manual_reset_restores_brightness_after_batched_adjustment(hass: HomeAssistant) -> None:
    lights = [RecordingLight("light.reset_a", is_on=True), RecordingLight("light.reset_b", is_on=True)]
    for light in lights:
        light._attr_supported_features = LightEntityFeature.TRANSITION
    await _setup_lights_and_groups(hass, lights, [])
    entity_ids = [light.entity_id for light in lights]
    entry = _controller_entry(hass, title="Reset", options=dict(_BASE_CONTROLLER_OPTIONS), entity_ids=entity_ids)
    await _setup_entries(hass, [entry])
    controller: Controller = entry.runtime_data

    with patch.object(controller, "_async_get_shared_adaptive_values", return_value=AdaptiveValues(60, 3700, 0)):
        await controller.async_refresh(entity_ids, transition_override=0)
        await hass.async_block_till_done()
        assert [light.brightness for light in lights] == [153, 153]

        started = dt_util.utcnow()
        await hass.services.async_call(
            "light", "turn_on", {"entity_id": entity_ids, "brightness": 40, "transition": 0.5}, blocking=True
        )
        await hass.async_block_till_done()
        assert [light.turn_on_calls[-1] for light in lights] == [
            {ATTR_BRIGHTNESS: 40, "transition": 0.5},
            {ATTR_BRIGHTNESS: 40, "transition": 0.5},
        ]
        for entity_id in entity_ids:
            managed = controller.get_light(entity_id)
            assert managed is not None
            assert managed.is_transitioning(started)
            assert managed.last_applied_attrs == {ATTR_COLOR_TEMP_KELVIN: 3700}

        await hass.services.async_call(
            DOMAIN, SERVICE_SET_MANUAL_CONTROL, {"entity_id": entity_ids, "manual_control": False}, blocking=True
        )
        await hass.async_block_till_done()
        assert [light.brightness for light in lights] == [153, 153]


async def test_manual_release_restores_cached_target_only_for_on_lights(hass: HomeAssistant) -> None:
    lamp = RecordingLight("light.reading", is_on=True)
    off = RecordingLight("light.off")
    await _setup_lights_and_groups(hass, [lamp, off], [])
    entry = _controller_entry(
        hass, title="Reading", options=dict(_BASE_CONTROLLER_OPTIONS), entity_ids=[lamp.entity_id, off.entity_id]
    )
    await _setup_entries(hass, [entry])
    controller: Controller = entry.runtime_data
    with patch.object(controller, "_async_get_shared_adaptive_values", return_value=AdaptiveValues(60, 3700, 0)):
        await controller.async_refresh(transition_override=0)
        await hass.async_block_till_done()
        assert lamp.brightness == 153
        await hass.services.async_call(
            "light", "turn_on", {"entity_id": lamp.entity_id, "brightness": 40}, blocking=True
        )
        await hass.async_block_till_done()
        assert lamp.brightness == 40
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"controller_id": entry.entry_id, "manual_control": False},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert lamp.brightness == 153
        assert not off.turn_on_calls


@pytest.mark.parametrize(
    ("workaround", "adjustment", "transition", "batch", "expected_transitions"),
    [
        (WorkaroundType.TRADFRI_Z2M, {ATTR_BRIGHTNESS: 70}, 0.2, True, [0.2]),
        (WorkaroundType.KAJPLATS, {ATTR_COLOR_TEMP_KELVIN: 3700}, 0.2, True, [0.2]),
        (WorkaroundType.TRADFRI_Z2M, {ATTR_BRIGHTNESS: 70, ATTR_COLOR_TEMP_KELVIN: 3700}, 0.2, False, [0.1, 0.1]),
        (WorkaroundType.TRADFRI, {ATTR_BRIGHTNESS: 70}, 0.2, False, [0]),
        (WorkaroundType.TRADFRI, {ATTR_BRIGHTNESS: 70}, 0, True, [0]),
    ],
)
async def test_adjustment_batches_only_when_workaround_leaves_it_unchanged(
    hass: HomeAssistant,
    workaround: WorkaroundType,
    adjustment: dict[str, int],
    transition: float,
    batch: bool,
    expected_transitions: list[float],
) -> None:
    lights = [RecordingLight("light.workaround_a", is_on=True), RecordingLight("light.workaround_b", is_on=True)]
    for light in lights:
        light._attr_supported_features = LightEntityFeature.TRANSITION
    await _setup_lights_and_groups(hass, lights, [])
    entity_ids = [light.entity_id for light in lights]
    entry = _controller_entry(hass, title="Workaround", options=dict(_BASE_CONTROLLER_OPTIONS), entity_ids=entity_ids)
    await _setup_entries(hass, [entry])
    controller: Controller = entry.runtime_data
    adapter = controller.light_controller
    for light in lights:
        light.turn_on_calls.clear()
        adapter.set_workaround(light.entity_id, workaround, split_delay_ms=0)

    with (
        patch.object(controller, "async_compute_adaptive_patch", return_value=None),
        patch.object(adapter, "async_apply_turn_on_with_patch", wraps=adapter.async_apply_turn_on_with_patch) as apply,
    ):
        await hass.services.async_call(
            "light", "turn_on", {"entity_id": entity_ids, "transition": transition, **adjustment}, blocking=True
        )
        await hass.async_block_till_done()

    assert apply.await_count == (0 if batch else len(lights))
    for light in lights:
        assert [call["transition"] for call in light.turn_on_calls] == expected_transitions


async def test_nested_group_resolves_to_leaves(hass: HomeAssistant) -> None:
    bulb_1 = RecordingLight("light.nested_bulb_1")
    bulb_2 = RecordingLight("light.nested_bulb_2")
    bulb_3 = RecordingLight("light.nested_bulb_3")
    await _setup_lights_and_groups(
        hass,
        [bulb_1, bulb_2, bulb_3],
        [
            _group_config("Subgroup", "subgroup", ["light.nested_bulb_2", "light.nested_bulb_3"]),
            _group_config("Top Group", "top_group", ["light.nested_bulb_1", "light.subgroup"]),
        ],
    )

    entry = _controller_entry(
        hass,
        title="Nested Controller",
        options=dict(_BASE_CONTROLLER_OPTIONS),
        entity_ids=["light.nested_bulb_1", "light.nested_bulb_2", "light.nested_bulb_3"],
    )
    await _setup_entries(hass, [entry])

    expected_1 = await _expected_turn_on_patch(entry, "light.nested_bulb_1")
    expected_2 = await _expected_turn_on_patch(entry, "light.nested_bulb_2")
    expected_3 = await _expected_turn_on_patch(entry, "light.nested_bulb_3")

    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.top_group"},
        blocking=True,
    )
    await hass.async_block_till_done()

    _assert_turn_on_payload(bulb_1, expected_1)
    _assert_turn_on_payload(bulb_2, expected_2)
    _assert_turn_on_payload(bulb_3, expected_3)


async def test_dev_config_topology_smoke(hass: HomeAssistant) -> None:
    white_ct = RecordingLight("light.demo_white_ct")
    rgbw = RecordingLight("light.demo_rgbw")
    white_only = RecordingLight("light.demo_white_only")
    tradfri = RecordingLight("light.demo_tradfri")
    await _setup_lights_and_groups(
        hass,
        [white_ct, rgbw, white_only, tradfri],
        [
            _group_config(
                "Demo Cross-Controller Group",
                "demo_group",
                ["light.demo_white_ct", "light.demo_rgbw", "light.demo_white_only"],
            ),
            _group_config(
                "Demo Nested Group",
                "demo_nested_group",
                ["light.demo_cross_controller_group", "light.demo_tradfri"],
            ),
        ],
    )

    entry_a = _controller_entry(
        hass,
        title="Controller A",
        options=dict(_BASE_CONTROLLER_OPTIONS),
        entity_ids=["light.demo_white_ct", "light.demo_rgbw"],
    )
    entry_b = _controller_entry(
        hass,
        title="Controller B",
        options=dict(_BASE_CONTROLLER_OPTIONS),
        entity_ids=["light.demo_white_only", "light.demo_tradfri"],
    )
    await _setup_entries(hass, [entry_a, entry_b])

    expected_white_ct = await _expected_turn_on_patch(entry_a, "light.demo_white_ct")
    expected_rgbw = await _expected_turn_on_patch(entry_a, "light.demo_rgbw")
    expected_white_only = await _expected_turn_on_patch(entry_b, "light.demo_white_only")
    expected_tradfri = await _expected_turn_on_patch(entry_b, "light.demo_tradfri")

    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.demo_nested_group"},
        blocking=True,
    )
    await hass.async_block_till_done()

    _assert_turn_on_payload(white_ct, expected_white_ct)
    _assert_turn_on_payload(rgbw, expected_rgbw)
    _assert_turn_on_payload(white_only, expected_white_only)
    _assert_turn_on_payload(tradfri, expected_tradfri)


async def test_group_with_target_area_selector_routes_per_child(hass: HomeAssistant) -> None:
    managed_a = RecordingLight("light.area_managed_a")
    managed_b = RecordingLight("light.area_managed_b")
    foreign = RecordingLight("light.area_foreign")
    await _setup_lights_and_groups(
        hass,
        [managed_a, managed_b, foreign],
        [_group_config("Area Group", "area_group", ["light.area_managed_a", "light.area_managed_b"])],
    )

    entry = _controller_entry(
        hass,
        title="Area Controller",
        options=dict(_BASE_CONTROLLER_OPTIONS),
        entity_ids=["light.area_managed_a", "light.area_managed_b"],
    )
    await _setup_entries(hass, [entry])

    area = ar.async_get(hass).async_create("Living Room")
    entity_registry = er.async_get(hass)
    entity_registry.async_update_entity("light.area_group", area_id=area.id)
    entity_registry.async_update_entity("light.area_foreign", area_id=area.id)

    expected_a = await _expected_turn_on_patch(entry, "light.area_managed_a")
    expected_b = await _expected_turn_on_patch(entry, "light.area_managed_b")

    await hass.services.async_call(
        "light",
        "turn_on",
        {"area_id": area.id},
        blocking=True,
    )
    await hass.async_block_till_done()

    _assert_turn_on_payload(managed_a, expected_a)
    _assert_turn_on_payload(managed_b, expected_b)
    assert foreign.turn_on_calls == [{}]


async def test_fractional_transition_reaches_each_light_and_is_tracked(hass: HomeAssistant) -> None:
    lights = [RecordingLight("light.fade_a"), RecordingLight("light.fade_b")]
    for light in lights:
        light._attr_supported_features = LightEntityFeature.TRANSITION
    await _setup_lights_and_groups(hass, lights, [])
    entity_ids = [light.entity_id for light in lights]
    entry = _controller_entry(hass, title="Fade", options=dict(_BASE_CONTROLLER_OPTIONS), entity_ids=entity_ids)
    await _setup_entries(hass, [entry])

    started = datetime(2024, 6, 21, 12, tzinfo=UTC)
    with freeze_time(started, real_asyncio=True):
        await hass.services.async_call("light", "turn_on", {"entity_id": entity_ids, "transition": 0.5}, blocking=True)
        await hass.async_block_till_done()

    assert [light.turn_on_calls[-1]["transition"] for light in lights] == [0.5, 0.5]
    for entity_id in entity_ids:
        managed = entry.runtime_data.get_light(entity_id)
        assert managed is not None
        assert managed.is_transitioning(started)
