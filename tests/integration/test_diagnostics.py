"""Verify that diagnostics don't publish a home's coordinates."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from freezegun import freeze_time
from homeassistant.components.diagnostics import REDACTED
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adaptive_lighting_redux.const import CONF_CONTROLLER_NAME, CONF_SUNRISE_EVENT, DOMAIN
from custom_components.adaptive_lighting_redux.diagnostics import (
    _build_today_sun_events,
    async_get_config_entry_diagnostics,
)
from custom_components.adaptive_lighting_redux.horizon import HorizonError, HorizonProfile, HorizonRequestError
from custom_components.adaptive_lighting_redux.horizon_cache import HorizonCache
from custom_components.adaptive_lighting_redux.sun_events import SunEventId


@pytest.mark.parametrize("visible_anchor", [False, True])
async def test_pvgis_only_receives_coordinates_for_visible_anchors(hass: HomeAssistant, visible_anchor: bool) -> None:
    latitude, longitude = 52.123456, 4.123456
    await hass.config.async_update(latitude=latitude, longitude=longitude)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_CONTROLLER_NAME: "Living Room"},
        options={CONF_SUNRISE_EVENT: SunEventId.VISIBLE_SUNRISE.value} if visible_anchor else {},
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.adaptive_lighting_redux.horizon_cache.async_fetch_pvgis_horizon",
        return_value=HorizonProfile((0.0, 180.0), (1.0, 2.0)),
    ) as fetch:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        dump = await async_get_config_entry_diagnostics(hass, entry)

    horizon = dump["horizon_profile"]
    assert isinstance(horizon, dict)
    assert horizon["available"] is visible_anchor
    if visible_anchor:
        fetch.assert_awaited_once()
        assert fetch.await_args is not None
        assert fetch.await_args.args[1:] == (latitude, longitude)
    else:
        fetch.assert_not_awaited()


@pytest.mark.parametrize("pvgis_fails", [False, True])
async def test_diagnostics_redacts_location(hass: HomeAssistant, pvgis_fails: bool) -> None:
    latitude = 52.123456
    longitude = 4.123456
    await hass.config.async_update(latitude=latitude, longitude=longitude)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_CONTROLLER_NAME: "Living Room", "latitude": latitude},
        options={"longitude": longitude},
    )
    entry.add_to_hass(hass)
    with patch.object(
        HorizonCache,
        "async_get_horizon",
        return_value=HorizonProfile((0.0, 180.0), (1.0, 2.0)),
        side_effect=HorizonRequestError(f"PVGIS failed: ?lat={latitude}&lon={longitude}") if pvgis_fails else None,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        dump = await async_get_config_entry_diagnostics(hass, entry)

    data, options, horizon = dump["data"], dump["options"], dump["horizon_profile"]
    assert isinstance(data, dict) and isinstance(options, dict) and isinstance(horizon, dict)
    assert data["latitude"] == REDACTED
    assert options["longitude"] == REDACTED
    assert data[CONF_CONTROLLER_NAME] == "Living Room"
    assert dump["today_sun_events"]
    assert "latitude" not in horizon
    assert "longitude" not in horizon
    assert horizon["available"] is not pvgis_fails
    serialized = json.dumps(dump)
    assert str(latitude) not in serialized and str(longitude) not in serialized
    if pvgis_fails:
        assert horizon["error"] == "HorizonRequestError"
    else:
        assert horizon["heights_deg"] == [1.0, 2.0]


async def test_diagnostics_reports_uncomputable_sun_events(hass: HomeAssistant) -> None:
    await hass.config.async_update(latitude=80.0, longitude=4.0)
    with (
        freeze_time("2026-12-21"),
        patch.object(HorizonCache, "async_get_horizon", return_value=HorizonProfile((0.0, 180.0), (1.0, 2.0))),
        patch(
            "custom_components.adaptive_lighting_redux.diagnostics.visible_sun_events_from_horizon",
            side_effect=HorizonError("Cannot calculate a visible event"),
        ),
    ):
        events, horizon = await _build_today_sun_events(hass)

    sunrise = next(event for event in events if event["event"] == "sunrise")
    assert sunrise["available"] is False
    assert sunrise["reason"]
    assert horizon["visible_events_error"] == "Cannot calculate a visible event"
