---
title: Solar events
description: Anchors and how visible sunrise/sunset are computed.
---

Adaptive Lighting's curve has two anchors: a **morning event** and an **evening event**. Adaptation ramps brightness and color temperature up to the configured maxima between those anchors and back down outside them. You can pick from 18 different solar events (9 in the morning, 9 in the evening), letting you align your lights with the kind of dawn or dusk you actually experience.

## Available events

Listed in chronological order of when each occurs during the day.

### Morning events (`sunrise_event`)

| Event | What it is |
|---|---|
| Astronomical dawn (`astronomical_dawn`) | Sun 18° below horizon — sky is no longer fully dark. |
| Nautical dawn (`nautical_dawn`) | Sun 12° below horizon — horizon becomes distinguishable at sea. |
| Civil dawn (`civil_dawn`) | Sun 6° below horizon — outdoor activities feasible without artificial light. |
| Blue hour start (morning) | Sun 6° below horizon — same as civil dawn. |
| Blue hour end (morning) | Sun 4° below horizon. |
| Golden hour start (morning) | Sun 4° below horizon — same as blue hour end. |
| **Sunrise** (`sunrise`) | Center of the sun crosses the geometric horizon. **Default.** |
| Golden hour end (morning) | Sun 6° above horizon. |
| **Visible sunrise** (`visible_sunrise`) | Sun crosses the **terrain horizon** at your location (uses PVGIS data, see below). |

### Evening events (`sunset_event`)

| Event | What it is |
|---|---|
| Golden hour start (evening) | Sun 6° above horizon. |
| **Visible sunset** (`visible_sunset`) | Sun crosses the **terrain horizon** at your location. |
| **Sunset** (`sunset`) | Center of the sun crosses the geometric horizon. **Default.** |
| Golden hour end (evening) | Sun 4° below horizon. |
| Blue hour start (evening) | Sun 4° below horizon. |
| Blue hour end (evening) | Sun 6° below horizon. |
| Civil dusk (`civil_dusk`) | Sun 6° below horizon. |
| Nautical dusk (`nautical_dusk`) | Sun 12° below horizon. |
| Astronomical dusk (`astronomical_dusk`) | Sun 18° below horizon. |

## Visible sunrise and visible sunset

Standard sunrise/sunset assume a flat horizon. If you live in a valley, behind a mountain, or in a city with a tall horizon line, the sun *appears* much later in the morning and disappears much earlier in the evening than the geometric calculation suggests.

Adaptive Lighting Redux loads a **terrain horizon profile** for your location in the background when a controller first needs it. It checks the disk cache and, if necessary, fetches it from the EU's [PVGIS *printhorizon* service](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en) (`https://re.jrc.ec.europa.eu/api/v5_3/printhorizon`). The profile contains horizon height in degrees for many compass-azimuth samples around your home. *Visible sunrise* and *visible sunset* are the moments the sun actually clears (or drops behind) that real horizon.

### Caching

The PVGIS response is cached:

- In memory for the lifetime of the running HA process.
- On disk under `<config>/.storage/adaptive_lighting_redux/pvgis_<lat>_<lon>.csv`.

Subsequent restarts read from the disk cache and do **not** make outbound requests. The cache key is rounded latitude/longitude, so two HA instances at the same location share the same file.

### Failure handling

While the terrain profile loads or if PVGIS is unavailable, live adaptation and previews use geometric sunrise and sunset. Once the profile is available, the next scheduled update can use terrain-aware times. While a visible anchor is configured, the first retry is after 15 minutes. The delay doubles after each failure, up to 6 hours. The Home Assistant log shows the first failure, its retry time, and recovery. Enable debug logging to see each fetch, retry attempt, and scheduled retry. The diagnostics dump reports whether a readable profile is cached ([Debugging](../debugging/)).

## Polar conditions

At extreme latitudes, some solar events may not occur on a given day (e.g. the sun never rises in polar winter, or never sets in polar summer). When the configured anchor event cannot be computed, the resolved anchor is `None` and Adaptive Lighting uses the **DaylightWindow** effective sunrise/sunset as fallback zero-crossings for the brightness curve. This guarantees smooth adaptation everywhere on Earth. The diagnostics dump shows which event was actually used per tick.

## Offsets

After the anchor event time is resolved you can shift it:

- **Sunrise/sunset offset (minutes, ±180):** moves the anchor earlier (negative) or later (positive). Useful to start ramping up before the actual sunrise so the room is bright by the time you wake up.

## Mirror mapping

Each morning event has an evening counterpart used internally for graphing and for sleep-mode boundary checks: e.g. `civil_dawn` ↔ `civil_dusk`, `golden_hour_start_morning` ↔ `golden_hour_end_evening`, `visible_sunrise` ↔ `visible_sunset`. You don't need to think about this — it is handled automatically.

## See it in your diagnostics

Every diagnostics download for an Adaptive Lighting controller includes the full **today's sun events** table — every supported anchor with its UTC and local time, plus the resolved horizon height for visible sunrise/sunset. Use it to verify the events are computed where you expect them to be. See [Debugging](../debugging/).
