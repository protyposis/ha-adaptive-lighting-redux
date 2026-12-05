"""Verify that diagnostics don't publish a home's coordinates."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from freezegun import freeze_time
from homeassistant.components.diagnostics import REDACTED
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.adaptive_lighting_redux.const import CONF_CONTROLLER_NAME, DOMAIN
from custom_components.adaptive_lighting_redux.diagnostics import (
    _build_today_sun_events,
    async_get_config_entry_diagnostics,
)
from custom_components.adaptive_lighting_redux.horizon import HorizonError, HorizonProfile, HorizonRequestError
from custom_components.adaptive_lighting_redux.horizon_cache import HorizonCache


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

    assert dump["data"]["latitude"] == REDACTED
    assert dump["options"]["longitude"] == REDACTED
    assert "latitude" not in dump["horizon_profile"]
    assert "longitude" not in dump["horizon_profile"]
    assert dump["horizon_profile"]["available"] is not pvgis_fails
    if pvgis_fails:
        assert dump["horizon_profile"]["error"] == "HorizonRequestError"
    else:
        assert dump["horizon_profile"]["heights_deg"] == [1.0, 2.0]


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
