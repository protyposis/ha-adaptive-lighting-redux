---
title: Solar events
description: Anchors, fallback chains, and how visible sunrise/sunset are computed.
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

Adaptive Lighting Redux fetches a **terrain horizon profile** for your location from the EU's [PVGIS *printhorizon* service](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en) the first time it is needed (`https://re.jrc.ec.europa.eu/api/v5_3/printhorizon`). The profile contains horizon height in degrees for many compass-azimuth samples around your home. *Visible sunrise* and *visible sunset* are the moments the sun actually clears (or drops behind) that real horizon.

### Caching

The PVGIS response is cached:

- In memory for the lifetime of the running HA process.
- On disk under `<config>/.storage/adaptive_lighting_redux/pvgis_<lat>_<lon>.csv`.

Subsequent restarts read from the disk cache and do **not** make outbound requests. The cache key is rounded latitude/longitude, so two HA instances at the same location share the same file.

### Failure handling

If the PVGIS request fails (no internet, service down, location unsupported) **visible sunrise/sunset are simply unavailable**. Picking either as your anchor in that situation falls back through the chain below — your lights still adapt, just against the geometric event instead of the visible one. The diagnostics dump exposes the exact failure reason ([Debugging](../debugging/)).

## Fallback chain

Some anchors do not exist on a given day at every latitude — for example astronomical dawn never occurs north of the polar circle in summer (the sun never goes 18° below the horizon). Adaptive Lighting falls back to the next available event in this chain:

**Morning backbone:** *your chosen event* → golden hour end (morning) → sunrise → civil dawn → nautical dawn → astronomical dawn.

**Evening backbone:** *your chosen event* → golden hour start (evening) → sunset → civil dusk → nautical dusk → astronomical dusk.

If none of those resolve (extreme polar conditions in midsummer or midwinter), Adaptive Lighting uses static fallback times of **06:00 local** for sunrise and **18:00 local** for sunset. This guarantees adaptation never stops working anywhere on Earth. The diagnostics dump shows which event was actually used per tick.

## Offsets and clamps

After the anchor event time is resolved you can shift it:

- **Sunrise/sunset offset (minutes, ±180):** moves the anchor earlier (negative) or later (positive). Useful to start ramping up before the actual sunrise so the room is bright by the time you wake up.
- **Earliest/latest sunrise & sunset (clock times):** clamp the resolved time to a window. Combat midnight sun in summer (set *latest sunrise* to e.g. 07:00) or polar night in winter (set *earliest sunrise* to e.g. 09:00). The flow rejects an *earliest* time that is not strictly before its *latest* counterpart.

The clamps are applied **after** the offset and the fallback chain, so they always win.

## Mirror mapping

Each morning event has an evening counterpart used internally for graphing and for sleep-mode boundary checks: e.g. `civil_dawn` ↔ `civil_dusk`, `golden_hour_start_morning` ↔ `golden_hour_end_evening`, `visible_sunrise` ↔ `visible_sunset`. You don't need to think about this — it is handled automatically.

## See it in your diagnostics

Every diagnostics download for an Adaptive Lighting controller includes the full **today's sun events** table — every supported anchor with its UTC and local time, plus the resolved horizon height for visible sunrise/sunset. Use it to verify the events are computed where you expect them to be. See [Debugging](../debugging/).
