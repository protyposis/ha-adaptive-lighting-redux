from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from custom_components.adaptive_lighting_redux.capability_checker import LightCapabilities
from custom_components.adaptive_lighting_redux.const import WorkaroundType
from custom_components.adaptive_lighting_redux.controller import ScheduleOverride
from custom_components.adaptive_lighting_redux.daylight_control import DaylightWindow
from custom_components.adaptive_lighting_redux.diagnostics import (
    _visible_event_fields,
    async_get_config_entry_diagnostics,
)
from custom_components.adaptive_lighting_redux.managed_light import LightOverrides, ManagedLight
from custom_components.adaptive_lighting_redux.manual_control import ManualState
from custom_components.adaptive_lighting_redux.sun_tracker import AdaptiveValues, SolarEvents


def _make_light(
    entity_id: str,
    *,
    is_on: bool = False,
    sleep_mode: bool = False,
    workaround: WorkaroundType = WorkaroundType.NONE,
    caps: LightCapabilities | None = None,
    brightness_manual: bool = False,
    color_manual: bool = False,
) -> ManagedLight:
    light = ManagedLight(entity_id=entity_id, overrides=LightOverrides(), workaround=workaround)
    light.is_on = is_on
    light.sleep_mode = sleep_mode
    light._capabilities = caps
    light._manual = ManualState(brightness_manual=brightness_manual, color_manual=color_manual)
    return light


def _make_entry(
    entry_id: str,
    title: str,
    options: dict,
    lights: dict,
    *,
    solar_events: SolarEvents | None = None,
    daylight_window_real: DaylightWindow | None = None,
    daylight_window_user: DaylightWindow | None = None,
    schedule_override: ScheduleOverride | None = None,
) -> SimpleNamespace:
    class FakeLightController:
        def get_workaround_type(self, _entity_id: str) -> WorkaroundType:
            return WorkaroundType.NONE

    class FakeController:
        def __init__(self) -> None:
            self.managed_entity_ids = list(lights.keys())
            self._lights = lights
            self.light_controller = FakeLightController()
            self._daylight_window_real = daylight_window_real
            self._daylight_window_user = daylight_window_user
            self._schedule_override = (
                schedule_override
                if schedule_override is not None
                else ScheduleOverride(wake_time=None, sleep_time=None)
            )

        def get_light(self, entity_id: str) -> ManagedLight | None:
            return self._lights.get(entity_id)

        _solar_events: SolarEvents | None = solar_events

        async def async_get_current_sun_elevation_deg(self) -> float:
            return 42.0

        async def async_get_current_adaptive_values(self, _entity_id: str) -> AdaptiveValues:
            return AdaptiveValues(brightness_pct=80, color_temp_kelvin=4000, sun_position=0.5)

    entry = SimpleNamespace(
        entry_id=entry_id,
        title=title,
        options=options,
        data={},
        subentries={},
        runtime_data=FakeController(),
    )
    return entry


@pytest.mark.asyncio
async def test_diagnostics_returns_entry_metadata() -> None:
    entry = _make_entry("entry-1", "Living Room", {"interval": 90}, {})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    assert result["entry_id"] == "entry-1"
    assert result["title"] == "Living Room"
    assert result["options"] == {"interval": 90}
    assert result["lights"] == {}


@pytest.mark.asyncio
async def test_diagnostics_light_with_no_capabilities() -> None:
    light = _make_light("light.kitchen", is_on=True)
    entry = _make_entry("e1", "T", {}, {"light.kitchen": light})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    info = result["lights"]["light.kitchen"]
    assert info["is_on"] is True
    assert info["sleep_mode"] is False
    assert info["workaround"] == WorkaroundType.NONE.value
    assert info["capabilities"] is None
    assert info["manual"]["brightness_manual"] is False
    assert info["manual"]["color_manual"] is False
    assert info["adaptive_brightness_pct"] == 80
    assert info["adaptive_color_temp_kelvin"] == 4000
    assert result["solar_events"] is None
    assert result["daylight_window_real"] is None
    assert result["daylight_window_user"] is None
    assert result["sun_elevation_deg"] == 42.0


@pytest.mark.asyncio
async def test_diagnostics_light_with_capabilities() -> None:
    from custom_components.adaptive_lighting_redux.capability_checker import CM_BRIGHTNESS, CM_COLOR_TEMP

    caps = LightCapabilities(entity_id="light.bedroom", supported_color_modes=frozenset({CM_BRIGHTNESS, CM_COLOR_TEMP}))
    light = _make_light("light.bedroom", is_on=False, caps=caps, brightness_manual=True)
    entry = _make_entry("e1", "T", {}, {"light.bedroom": light})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    info = result["lights"]["light.bedroom"]
    assert info["capabilities"] is not None
    assert info["capabilities"]["supports_brightness"] is True
    assert info["capabilities"]["supports_color_temp"] is True
    assert info["capabilities"]["is_onoff_only"] is False
    assert info["manual"]["brightness_manual"] is True


@pytest.mark.asyncio
async def test_diagnostics_serializes_solar_events_and_daylight_windows() -> None:
    moment = datetime(2026, 5, 19, 12, tzinfo=UTC)
    solar_events = SolarEvents(
        dawn=moment,
        noon=moment + timedelta(hours=1),
        dusk=moment + timedelta(hours=2),
        sunrise=None,
        sunset=None,
        raw_sunrise=moment + timedelta(minutes=5),
        raw_sunset=moment + timedelta(minutes=115),
        visible_sunrise=None,
        visible_sunset=moment + timedelta(minutes=116),
        morning_ramp_start=None,
        morning_ramp_end=moment + timedelta(minutes=20),
        evening_ramp_start=moment + timedelta(minutes=100),
        evening_ramp_end=None,
    )
    real_window = DaylightWindow(
        effective_dawn=moment + timedelta(minutes=1),
        effective_sunrise=moment + timedelta(minutes=2),
        effective_sunset=moment + timedelta(minutes=3),
        effective_dusk=moment + timedelta(minutes=4),
    )
    user_window = DaylightWindow(
        effective_dawn=moment + timedelta(minutes=11),
        effective_sunrise=moment + timedelta(minutes=12),
        effective_sunset=moment + timedelta(minutes=13),
        effective_dusk=moment + timedelta(minutes=14),
    )
    entry = _make_entry(
        "e1",
        "T",
        {},
        {},
        solar_events=solar_events,
        daylight_window_real=real_window,
        daylight_window_user=user_window,
    )

    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    assert result["solar_events"] == {
        "dawn": moment.isoformat(),
        "noon": (moment + timedelta(hours=1)).isoformat(),
        "dusk": (moment + timedelta(hours=2)).isoformat(),
        "sunrise": None,
        "sunset": None,
        "raw_sunrise": (moment + timedelta(minutes=5)).isoformat(),
        "raw_sunset": (moment + timedelta(minutes=115)).isoformat(),
        "visible_sunrise": None,
        "visible_sunset": (moment + timedelta(minutes=116)).isoformat(),
        "morning_ramp_start": None,
        "morning_ramp_end": (moment + timedelta(minutes=20)).isoformat(),
        "evening_ramp_start": (moment + timedelta(minutes=100)).isoformat(),
        "evening_ramp_end": None,
    }
    assert result["daylight_window_real"] == {
        "effective_dawn": (moment + timedelta(minutes=1)).isoformat(),
        "effective_sunrise": (moment + timedelta(minutes=2)).isoformat(),
        "effective_sunset": (moment + timedelta(minutes=3)).isoformat(),
        "effective_dusk": (moment + timedelta(minutes=4)).isoformat(),
    }
    assert result["daylight_window_user"] == {
        "effective_dawn": (moment + timedelta(minutes=11)).isoformat(),
        "effective_sunrise": (moment + timedelta(minutes=12)).isoformat(),
        "effective_sunset": (moment + timedelta(minutes=13)).isoformat(),
        "effective_dusk": (moment + timedelta(minutes=14)).isoformat(),
    }


@pytest.mark.asyncio
async def test_diagnostics_unmanaged_light_marked_not_managed() -> None:
    class FakeController:
        managed_entity_ids = ["light.ghost"]
        light_controller = SimpleNamespace(get_workaround_type=lambda _eid: WorkaroundType.NONE)
        _schedule_override = ScheduleOverride(wake_time=None, sleep_time=None)

        def get_light(self, _entity_id: str) -> None:
            return None

        _solar_events: None = None

        async def async_get_current_sun_elevation_deg(self) -> float:
            return 0.0

        async def async_get_current_adaptive_values(self, _entity_id: str) -> None:
            return None

    entry = SimpleNamespace(
        entry_id="e1",
        title="T",
        options={},
        data={},
        subentries={},
        runtime_data=FakeController(),
    )
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]
    assert result["lights"]["light.ghost"] == {"managed": False}


@pytest.mark.asyncio
async def test_diagnostics_sleep_mode_and_workaround() -> None:
    light = _make_light(
        "light.hall",
        sleep_mode=True,
        workaround=WorkaroundType.TRADFRI,
        color_manual=True,
    )
    entry = _make_entry("e1", "T", {}, {"light.hall": light})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    info = result["lights"]["light.hall"]
    assert info["sleep_mode"] is True
    assert info["workaround"] == WorkaroundType.TRADFRI.value
    assert info["manual"]["color_manual"] is True


@pytest.mark.asyncio
async def test_diagnostics_simulated_entry_returns_marker() -> None:
    devices = [{"name": "Demo", "unique_id": "demo", "color_modes": ["brightness"]}]
    entry = SimpleNamespace(
        entry_id="sim-1",
        title="Simulated Lights",
        options={},
        data={"entry_type": "simulated_lights", "simulated_devices": devices},
    )
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]
    assert result["entry_type"] == "simulated_lights"
    assert result["simulated_devices"] == devices
    assert "lights" not in result


@pytest.mark.asyncio
async def test_diagnostics_missing_runtime_data_returns_error_marker() -> None:
    entry = SimpleNamespace(
        entry_id="broken-1",
        title="Broken",
        options={"interval": 90},
        data={},
        subentries={},
    )
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]
    assert result["error"] == "controller_not_initialized"
    assert result["options"] == {"interval": 90}
    assert "lights" not in result


@pytest.mark.asyncio
async def test_diagnostics_includes_entry_data_and_subentries() -> None:
    subentry = SimpleNamespace(
        subentry_type="light",
        title="Kitchen",
        data={"light_entity_id": "light.kitchen", "workaround": "auto", "override_min_brightness": 5},
    )
    entry = SimpleNamespace(
        entry_id="e1",
        title="T",
        options={"interval": 90},
        data={"name": "Living Room"},
        subentries={"sub-1": subentry},
        runtime_data=None,
    )
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]
    assert result["data"] == {"name": "Living Room"}
    assert result["subentries"]["sub-1"] == {
        "subentry_type": "light",
        "title": "Kitchen",
        "data": {"light_entity_id": "light.kitchen", "workaround": "auto", "override_min_brightness": 5},
    }


@pytest.mark.asyncio
async def test_diagnostics_schedule_time_service_override() -> None:
    override = ScheduleOverride(wake_time=time(7, 30, 0), sleep_time=time(22, 15, 0))
    entry = _make_entry("e1", "T", {}, {}, schedule_override=override)
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    assert result["next_wake_time"] == "07:30:00 (service/once)"
    assert result["next_sleep_time"] == "22:15:00 (service/once)"


@pytest.mark.asyncio
async def test_diagnostics_schedule_time_settings_only() -> None:
    options = {"wake_time": "06:00:00", "sleep_time": "23:00:00"}
    entry = _make_entry("e1", "T", options, {})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    assert result["next_wake_time"] == "06:00:00 (settings)"
    assert result["next_sleep_time"] == "23:00:00 (settings)"


@pytest.mark.asyncio
async def test_diagnostics_schedule_time_absent_when_neither() -> None:
    entry = _make_entry("e1", "T", {}, {})
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    assert "next_wake_time" not in result
    assert "next_sleep_time" not in result


@pytest.mark.asyncio
async def test_diagnostics_schedule_time_service_override_takes_precedence() -> None:
    override = ScheduleOverride(wake_time=time(8, 0, 0), sleep_time=None)
    options = {"wake_time": "06:00:00", "sleep_time": "23:00:00"}
    entry = _make_entry("e1", "T", options, {}, schedule_override=override)
    result = await async_get_config_entry_diagnostics(None, entry)  # type: ignore[arg-type]

    assert result["next_wake_time"] == "08:00:00 (service/once)"
    assert result["next_sleep_time"] == "23:00:00 (settings)"


def test_visible_event_fields_ideal_time_is_utc_regardless_of_input_tz() -> None:
    # horizon.py builds event.ideal_time with a local tzinfo; the diagnostics
    # field labelled `ideal_time_utc` must convert that to UTC. Regression test
    # for the field previously emitting the raw local-aware value.
    berlin = ZoneInfo("Europe/Berlin")
    ideal_local = datetime(2026, 7, 1, 12, 0, 0, tzinfo=berlin)
    visible_local = datetime(2026, 7, 1, 5, 30, 0, tzinfo=berlin)
    event = SimpleNamespace(
        visible_time=visible_local,
        ideal_time=ideal_local,
        horizon_height_deg=12.0,
        visible_solar_elevation_deg=2.5,
        visible_azimuth_deg=70.0,
        ideal_horizon_height_deg=0.0,
        precision_seconds=60,
    )

    fields = _visible_event_fields(event, berlin)

    assert fields["ideal_time_utc"] == "2026-07-01T10:00:00+00:00"
    assert fields["ideal_time_local"] == "2026-07-01T12:00:00+02:00"
    assert fields["time_utc"] == "2026-07-01T03:30:00+00:00"
    assert fields["time_local"] == "2026-07-01T05:30:00+02:00"


def test_visible_event_fields_handles_missing_ideal_time() -> None:
    berlin = ZoneInfo("Europe/Berlin")
    visible_local = datetime(2026, 7, 1, 5, 30, 0, tzinfo=berlin)
    event = SimpleNamespace(
        visible_time=visible_local,
        ideal_time=None,
        horizon_height_deg=12.0,
        visible_solar_elevation_deg=2.5,
        visible_azimuth_deg=70.0,
        ideal_horizon_height_deg=None,
        precision_seconds=60,
    )

    fields = _visible_event_fields(event, berlin)

    assert fields["ideal_time_utc"] is None
    assert fields["ideal_time_local"] is None


def test_visible_event_fields_unavailable_when_visible_time_none() -> None:
    berlin = ZoneInfo("Europe/Berlin")
    event = SimpleNamespace(visible_time=None)

    fields = _visible_event_fields(event, berlin)

    assert fields == {"available": False, "reason": "horizon_data_unavailable_or_no_intersection"}
