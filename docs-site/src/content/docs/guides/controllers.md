---
title: Controller options
description: Every option exposed by the controller config flow.
---

A **controller** holds the global behavior shared by all lights attached to it. Open **Settings → Devices & Services → Adaptive Lighting Redux → \<controller\> → Configure** to edit any of the options below. Changes take effect immediately and any already-on light is refreshed straight away — no restart required.

The configuration dialog is divided into six sections to help you find settings quickly.

For a controller imported from YAML, Home Assistant reapplies its YAML settings and light list on startup. A YAML entry with the same name as a controller created in the UI does not overwrite that controller.

## General settings

| Option | Type | Default | Description |
|---|---|---|---|
| **Controller name** | string | `ALX` | A unique name for this controller in **Settings → Devices & services**. Renaming a controller frees the old name without changing existing entity IDs. |
| **When you adjust a light manually…** (`adapt_mode`) | enum | *Pause only the adjusted attribute* | What happens after a manual brightness/color change. See [Manual control](../manual-control/). |
| **Match colors across lights in the same room** (`room_color_normalization`) | bool | `false` | When on, lights sharing a Home Assistant **area** are clamped to a color temperature all of them can reach, so they look the same. Lights must be assigned to areas. |

### Manual control choices

| Value | Meaning |
|---|---|
| `adapt_all` | Keep adapting and override manual changes. |
| `adapt_partial` | **Default.** Only the attribute you changed is paused; the other keeps adapting. |
| `adapt_none` | Pause all adaptation for that light until manual control is reset. |

## Daily cycle

These settings shape the synthesized daylight window that drives the adaptation. See the [Daily cycle](../daily-cycle/) concept page for a deep dive into how these interact.

| Option | Type | Default | Description |
|---|---|---|---|
| **Wake time** (`wake_time`) | time | *none* | Optional. Shifts the morning brightness ramp to target this time. |
| **Sleep time** (`sleep_time`) | time | *none* | Optional. Shifts the evening brightness ramp to target this time. |
| **Sunrise anchor event** (`sunrise_event`) | enum | `sunrise` | Which solar event drives the morning end of the curve. See [Solar events](../solar-events/). |
| **Sunset anchor event** (`sunset_event`) | enum | `sunset` | Which solar event drives the evening start of the curve. |
| **Sunrise offset** (`sunrise_offset_minutes`) | int | `0` | Shift the sunrise anchor in minutes. |
| **Sunset offset** (`sunset_offset_minutes`) | int | `0` | Shift the sunset anchor in minutes. |
| **Minimum daylight length** (`daylight_min`) | duration | `8h` | Shortest synthesized sunrise→sunset daylight duration. |
| **Maximum daylight length** (`daylight_max`) | duration | `16h` | Longest synthesized sunrise→sunset daylight duration. |
| **Morning ramp minimum** (`morning_ramp_min`) | duration | `20m` | Shortest dawn→sunrise ramp. |
| **Morning ramp maximum** (`morning_ramp_max`) | duration | `1h 30m` | Longest dawn→sunrise ramp. |
| **Evening ramp minimum** (`evening_ramp_min`) | duration | `1h` | Shortest sunset→dusk ramp. |
| **Evening ramp maximum** (`evening_ramp_max`) | duration | `4h` | Longest sunset→dusk ramp. |

## Brightness adaptation

Controls how bright your lights get throughout the day. See [Brightness adaptation](../brightness-adaptation/) for more.

| Option | Type | Default | Description |
|---|---|---|---|
| **Minimum brightness** (`min_brightness`) | int | `15` | Lowest brightness set at night. |
| **Maximum brightness** (`max_brightness`) | int | `100` | Highest brightness set at midday. |

## Color adaptation

Controls the color temperature of your lights. See [Color adaptation](../color-adaptation/) for more.

| Option | Type | Default | Description |
|---|---|---|---|
| **Night color temperature** (`min_color_temp`) | int (K) | `2700` | Warmest color used at night. |
| **Midday color temperature** (`max_color_temp`) | int (K) | `6500` | Coolest color used at midday. |

## Sleep mode

Dedicated values used when [Sleep mode](../sleep-mode/) is active.

| Option | Type | Default | Description |
|---|---|---|---|
| **Sleep color temperature** (`sleep_color_temp`) | int (K) | `1000` | Color used in sleep mode. |
| **Sleep brightness** (`sleep_brightness`) | int | `1` | Brightness used in sleep mode. |
| **Auto-toggle on schedule** (`auto_sleep_mode`) | bool | `false` | Automatically enable sleep mode at the end of the daily cycle and disable it at the morning start. |
| **Sleep-mode toggle transition** (`sleep_transition`) | int (s) | `10` | Transition applied when sleep mode is toggled on or off. |

## Updates

Performance and transition settings for the adaptation.

| Option | Type | Default | Description |
|---|---|---|---|
| **Transition duration** (`transition`) | int (s) | `45` | How long lights take to blend to new values. |
| **Update interval** (`interval`) | int (s) | `90` | How often the adaptation recalculates values. |

:::tip
Keep `transition` ≤ `interval`. If transitions are longer than the interval, consecutive commands overlap and lights may appear to jitter.
:::

## Turn-on behavior

Optional transition applied specifically when a light is turned on by the user (or by a `light.turn_on` service call that does not already provide a `transition`).

| Option | Type | Default | Description |
|---|---|---|---|
| **Turn-on transition** (`turn_on_transition`) | int (s) | *none* | If set, this transition is used when the light is turned on and the service call does not include a `transition` already. Range 0–100 s. |

When left empty, the controller's regular **Transition duration** is used for turn-on events too. When set, it only applies to the transition when the light is off → on; already-on periodic refreshes continue using the regular transition.

An explicit `transition` in a `light.turn_on` call can use fractional seconds, such as `0.5`.

## Defaults at a glance

```yaml
# General settings
name: ALX
adapt_mode: adapt_partial
room_color_normalization: false

# Daily cycle
sunrise_event: sunrise
sunset_event: sunset
sunrise_offset_minutes: 0
sunset_offset_minutes: 0
daylight_min: "8:00:00"
daylight_max: "16:00:00"
morning_ramp_min: "0:20:00"
morning_ramp_max: "1:30:00"
evening_ramp_min: "1:00:00"
evening_ramp_max: "4:00:00"

# Brightness adaptation
min_brightness: 15
max_brightness: 100

# Color adaptation
min_color_temp: 2700
max_color_temp: 6500

# Sleep mode
sleep_color_temp: 1000
sleep_brightness: 1
auto_sleep_mode: false

# Updates
transition: 45
interval: 90

# Turn-on behavior
turn_on_transition:  # optional, not set by default
```

## What is *not* configurable on the controller

These behaviors are controlled per-light, not on the controller:

- **Control mode (workaround):** see [Light customization](../light-customization/#control-mode).
- **Per-light range overrides:** see [Light customization](../light-customization/#overrides).
- **Per-light manual-control mode:** override only for one light; the controller default applies otherwise.
