---
title: Daily cycle
description: How the adaptation shapes its synthesized daylight window.
---

The **Daily cycle** settings define the authoritative time window for all brightness and color temperature adaptation. Instead of following raw sunrise and sunset times, the adaptation synthesizes an **effective daylight window** that can be capped or extended to match your household schedule.

## The synthesized window

The adaptation calculates four key anchor points every day:

1.  **Effective Dawn:** The start of the morning brightness and color ramp.
2.  **Effective Sunrise:** The end of the morning ramp and the start of the midday plateau.
3.  **Effective Sunset:** The end of the midday plateau and the start of the evening ramp.
4.  **Effective Dusk:** The end of the evening ramp.

These points are centered on **solar noon** (the moment the sun is highest in the sky).

## Settings

Open **Settings → Devices & Services → Adaptive Lighting Redux → \<controller\> → Configure → Daily cycle** to adjust these values.

### Anchors and offsets

| Option | Default | Description |
|---|---|---|
| **Sunrise anchor event** (`sunrise_event`) | `sunrise` | The solar event used as the morning end-point. See [Solar events](../solar-events/) for all 18 anchors. |
| **Sunset anchor event** (`sunset_event`) | `sunset` | The solar event used as the evening start-point. |
| **Sunrise offset** (`sunrise_offset_minutes`) | `0` | Shift the sunrise anchor earlier (negative) or later (positive) in minutes. |
| **Sunset offset** (`sunset_offset_minutes`) | `0` | Shift the sunset anchor earlier (negative) or later (positive) in minutes. |

### Daylight duration limits

In extreme latitudes or seasons, the sun may stay up for 20 hours or barely rise at all. These limits ensure your lights still follow a reasonable schedule.

| Option | Default | Description |
|---|---|---|
| **Minimum daylight length** (`daylight_min`) | `8h` | Shortest synthesized sunrise-to-sunset window. Centers the window on solar noon. |
| **Maximum daylight length** (`daylight_max`) | `16h` | Longest synthesized sunrise-to-sunset window. |

### Twilight ramp limits

These settings control the transition period between night values and day values.

| Option | Default | Description |
|---|---|---|
| **Morning ramp minimum** (`morning_ramp_min`) | `20m` | Shortest dawn-to-sunrise ramp. |
| **Morning ramp maximum** (`morning_ramp_max`) | `1h 30m` | Longest dawn-to-sunrise ramp. |
| **Evening ramp minimum** (`evening_ramp_min`) | `1h` | Shortest sunset-to-dusk ramp. |
| **Evening ramp maximum** (`evening_ramp_max`) | `4h` | Longest sunset-to-dusk ramp. |

## Schedule overrides

You can optionally shift the morning or evening ramps to fixed times, ignoring the sun entirely for those segments.

| Option | Default | Description |
|---|---|---|
| **Wake time** (`wake_time`) | *none* | Optional time to shift the morning brightness ramp to. |
| **Sleep time** (`sleep_time`) | *none* | Optional time to shift the evening brightness ramp to. |

When **Wake time** is set, the morning ramp is shifted so that its *end* (Effective Sunrise) lands exactly on that time. The ramp width is preserved from the solar anchors. For example, if the sun-based ramp is 90 minutes long and you set Wake time to 07:00, the ramp will start at 05:30.

:::note
Schedule overrides only affect the **brightness curve**. The color temperature curve always follows the solar-derived daylight window to maintain a natural biological rhythm.
:::

## How it works (The Synthesis)

The adaptation engine follows this priority to build the window:

1.  **Calculate raw anchors:** Read the selected solar events (e.g., `sunrise` and `sunset`) from the [sun tracker](../solar-events/).
2.  **Apply offsets:** Shift the raw timestamps by the configured minutes.
3.  **Center and clamp duration:** Calculate the duration between sunrise and sunset. If it's outside the `daylight_min`/`max` range, expand or shrink it while keeping it centered on solar noon.
4.  **Resolve ramps:** Calculate the morning ramp (sunrise minus dawn) and evening ramp (dusk minus sunset). Clamp these durations to your configured `ramp_min`/`max` values.
5.  **Finalize window:** The resulting `effective_dawn`, `effective_sunrise`, `effective_sunset`, and `effective_dusk` timestamps are then used to calculate the percentage progress through each phase of the day.
