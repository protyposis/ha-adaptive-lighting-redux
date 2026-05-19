---
title: Daylight Control
description: Configure how Adaptive Lighting interprets sunrise, sunset, and twilight on every day of the year.
---

Daylight Control is a safety and stability feature that ensures your lighting cycle remains predictable even during extreme seasonal shifts or at high latitudes. It prevents the "endless day" or "instant night" behaviors that can occur when relying on raw astronomical events.

## Overview

In regions far from the equator, the duration of daylight changes dramatically throughout the year. During summer, the sun might set very late or not at all (polar day). In winter, daylight might only last a few hours (polar night).

Daylight Control solves this by synthesizing a **User Daylight Window** based on your constraints. It takes the raw solar events (like sunrise and sunset) and clamps them to a minimum and maximum duration centered around solar noon. This ensures that even on the longest day of the year, your lights will still transition to "evening" mode at a reasonable time, and even on the shortest day, you still get a guaranteed period of "daylight" brightness.

## Configuration fields

The following fields are available at the controller level to tune the daylight synthesis.

| Field | Default | Unit | Description |
|---|---|---|---|
| `daylight_min` | `08:00:00` | HH:MM:SS | The minimum duration of the daylight period. If the sun is up for less than this, the window is expanded. |
| `daylight_max` | `16:00:00` | HH:MM:SS | The maximum duration of the daylight period. If the sun is up for longer than this, the window is shrunk. |
| `morning_ramp_min` | `00:20:00` | HH:MM:SS | The minimum duration for the dawn-to-sunrise transition. |
| `morning_ramp_max` | `01:30:00` | HH:MM:SS | The maximum duration for the dawn-to-sunrise transition. |
| `evening_ramp_min` | `01:00:00` | HH:MM:SS | The minimum duration for the sunset-to-dusk transition. |
| `evening_ramp_max` | `04:00:00` | HH:MM:SS | The maximum duration for the sunset-to-dusk transition. |

## How it works

The Daylight Control engine operates as a synthesizer that creates an artificial timeline of four anchor points: **Effective Dawn**, **Effective Sunrise**, **Effective Sunset**, and **Effective Dusk**.

1. **Duration Clamping**: The engine calculates the raw daylight duration (time between sunrise and sunset). It then clamps this duration between your `daylight_min` and `daylight_max` settings.
2. **Solar Noon Centering**: The resulting "effective" daylight duration is centered exactly on solar noon. This keeps the light cycle synchronized with the highest point of the sun while ensuring the "day" part of the cycle doesn't start too early or end too late.
3. **Twilight Synthesis**: The ramp periods (morning and evening) are similarly clamped between their respective min/max values. If the raw twilight is very short (equator) or very long (high latitudes), the effective ramps are adjusted to stay within your preferred comfort range.
4. **Binary Fallback**: On polar days where the sun never sets, or polar nights where it never rises, the `astral` library cannot compute raw events. In these cases, the engine falls back to a binary state based on whether the sun is currently above or below the horizon, while still respecting the minimum/maximum duration constraints to provide a simulated cycle.

Adaptive Lighting Redux tracks two variants of the daylight window:
- **Real Window**: Based on raw astronomical events for your location.
- **User Window**: The synthesized window after applying your Daylight Control constraints. The integration uses the User Window for all adaptation logic.

## Disabling

To effectively disable Daylight Control and follow the raw astronomical sun cycle as closely as possible, you can set the constraints to their widest possible values:

- Set `daylight_min` to `00:00:00`
- Set `daylight_max` to `24:00:00`

With these settings, the engine will always find the raw duration to be within the allowed range, and the User Window will match the Real Window (except for the Solar Noon centering, which is always applied for stability).

## Examples

### Balanced Home (Default)

The default settings are designed for most temperate climates, ensuring at least 8 hours of "day" and capping it at 16 hours during summer peaks.

```yaml
# Standard configuration (UI defaults)
daylight_min: "08:00:00"
daylight_max: "16:00:00"
morning_ramp_max: "01:30:00"
evening_ramp_max: "04:00:00"
```

### High-Latitude Home (Nordic/Alaska)

In locations with extreme seasonal shifts, you might want to force a more consistent cycle to combat seasonal affective disorder or maintain a regular sleep schedule.

```yaml
# Force a consistent 10-12 hour day regardless of the sun
daylight_min: "10:00:00"
daylight_max: "12:00:00"
# Shorten the extremely long twilight ramps typical of the north
morning_ramp_max: "01:00:00"
evening_ramp_max: "01:30:00"
```

## Troubleshooting

You can inspect exactly how Daylight Control is calculating your window by looking at the **Diagnostics** dump for your controller.

1. Go to **Settings → Devices & Services**.
2. Find your **Adaptive Lighting Redux** controller.
3. Click the three dots (⋮) and select **Download diagnostics**.

In the JSON file, look for the `daylight_window_user` section. It will show the four ISO timestamps being used for today's adaptation.

### What does `solar_events: null` mean?

If you see `solar_events: null` in the diagnostics or logs, it means the `astral` library was unable to calculate any solar events for your location on the current day. This usually happens during the height of summer or winter at very high latitudes (inside the Arctic/Antarctic circles). 

In this state, the Daylight Control engine uses the **Binary Fallback** mode. It checks if the sun is above the horizon at solar noon; if it is, it treats the entire day as "sun up" and applies your `daylight_max` constraint to create a simulated day/night cycle.
