---
title: Privacy
description: What data Adaptive Lighting Redux stores and what it sends over the network.
---

Adaptive Lighting Redux is a local integration. It does not send telemetry, analytics, crash reports, or any other data about your installation, your usage, or your devices to any third party.

## Stored locally

The integration writes only to your Home Assistant configuration directory:

| Path | Contents | Sensitivity |
|---|---|---|
| `<config>/.storage/core.config_entries` | Controller settings and per-light overrides (managed by HA) | Configuration only |
| `<config>/.storage/adaptive_lighting_redux/pvgis_<lat>_<lon>.csv` | Cached terrain horizon profile from PVGIS, keyed by your latitude/longitude | Contains your approximate location (rounded to PVGIS resolution, ≈100 m) |

The horizon cache is a small CSV (a few hundred lines) of azimuth + horizon-height pairs. It contains no personal identifiers, no device names, and no usage history.

## Sent over the network

The integration makes **at most one** outbound network request per installation, ever:

- **Endpoint:** `https://re.jrc.ec.europa.eu/api/v5_3/printhorizon`
- **When:** The first time a controller starts, if no cached profile exists for the configured latitude/longitude.
- **What:** Your latitude and longitude (taken from your Home Assistant location settings) are sent as query parameters.
- **Why:** PVGIS, run by the European Commission's Joint Research Centre, returns the local terrain horizon. The integration uses this to compute when the sun actually clears or dips below mountains, buildings, or other obstacles — the **visible sunrise** and **visible sunset** anchors.
- **Cached forever:** The response is written to the cache file above and reused indefinitely. The integration never re-fetches.

If you do not want this request to happen:

- Do not select `visible_sunrise` or `visible_sunset` as a sun event anchor — the integration only contacts PVGIS when one of those events is needed.
- Or: pre-create an empty file at `<config>/.storage/adaptive_lighting_redux/pvgis_<lat>_<lon>.csv` to satisfy the cache check.

PVGIS terms and privacy policy are documented at <https://re.jrc.ec.europa.eu/pvg_static/en/about_pvgis.html>.

## What the integration reads from Home Assistant

The integration is a normal HA integration and accesses only:

- The `light.*` entities you explicitly attach to a controller (state, attributes, services).
- HA's location settings (latitude, longitude, time zone, elevation) to compute solar events.
- HA's entity, device, and area registries — solely to display friendly names in the config flow and to resolve room membership for the optional room-based color-temperature normalization.
- HA's service registry, to intercept `light.turn_on` and `light.toggle` calls (see [architecture](https://github.com/protyposis/ha-adaptive-lighting-redux#architecture-tldr)).

It does not read any other entities, automations, scripts, scenes, conversation logs, or HA Cloud data.

## Source code

The integration is open source. Audit the network and storage behavior yourself at <https://github.com/protyposis/ha-adaptive-lighting-redux>:

- Network: `custom_components/adaptive_lighting_redux/horizon.py` and `horizon_cache.py`.
- Storage: same two files.
- No other module performs I/O outside the HA service-call mechanism.
