---
title: Controller options
description: Every option exposed by the controller config flow.
---

A **controller** holds the global behavior shared by all lights attached to it. Open **Settings → Devices & Services → Adaptive Lighting Redux → \<controller\> → Configure** to edit any of the options below. Changes take effect immediately and any already-on light is refreshed straight away — no restart required.

## General

| Option | Type | Default | Description |
|---|---|---|---|
| **Controller name** | string | `ALX` | Identifies the controller. Used in switch/sleep entity IDs and as the device name. |
| **When you adjust a light manually…** (`adapt_mode`) | enum | *Pause only the adjusted attribute* | What happens after a manual brightness/color change. See [Manual control](../manual-control/). |
| **Match colors across lights in the same room** (`room_color_normalization`) | bool | `false` | When on, lights sharing a Home Assistant **area** are clamped to a color temperature all of them can reach, so they look the same. Lights must be assigned to areas. |

### Manual control choices

| Value | Meaning |
|---|---|
| `adapt_all` | Keep adapting and override manual changes. |
| `adapt_partial` | **Default.** Only the attribute you changed is paused; the other keeps adapting. |
| `adapt_none` | Pause all adaptation for that light until manual control is reset. |

## Daylight transitions

| Option | Type | Default | Description |
|---|---|---|---|
| **Night color temperature** (`min_color_temp`) | int (K) | `2700` | Warmest color used at night. Typical 1800–2700 K. |
| **Midday color temperature** (`max_color_temp`) | int (K) | `6500` | Coolest color used at solar noon. Typical 5000–6500 K. |
| **Minimum brightness** (`min_brightness`) | int (1-100 %) | `1` | Lowest brightness AL will set. Used at night and in sleep mode. |
| **Maximum brightness** (`max_brightness`) | int (1-100 %) | `100` | Highest brightness AL will set. Endpoint of the curve, **not** a proportional cap. |
| **Brightness curve** (`brightness_mode`) | enum | `natural` | `natural`, `linear`, `tanh`, or `circadian`. See [Brightness curves](../visualizations/). |
| **Color temperature curve** (`color_mode`) | enum | `circadian` | `elevation` or `circadian`. See below. |
| **Sunrise anchor event** (`sunrise_event`) | enum | `sunrise` | Which solar event drives the morning end of the curve. See [Solar events](../solar-events/). |
| **Sunset anchor event** (`sunset_event`) | enum | `sunset` | Which solar event drives the evening end of the curve. |
| **Sunrise offset** (`sunrise_offset_minutes`) | int (-180..180) | `0` | Shift the resolved sunrise earlier (negative) or later (positive). |
| **Sunset offset** (`sunset_offset_minutes`) | int (-180..180) | `0` | Shift the resolved sunset earlier (negative) or later (positive). |
| **Earliest sunrise** (`earliest_sunrise`) | time | *empty* | Never let the resolved sunrise be earlier than this clock time. Applied before daylight synthesis. |
| **Latest sunrise** (`latest_sunrise`) | time | *empty* | Never let the resolved sunrise be later than this clock time. Applied before daylight synthesis. |
| **Earliest sunset** (`earliest_sunset`) | time | *empty* | Never let the resolved sunset be earlier than this clock time. Applied before daylight synthesis. |
| **Latest sunset** (`latest_sunset`) | time | *empty* | Never let the resolved sunset be later than this clock time. Applied before daylight synthesis. |

`earliest_*` and `latest_*` are absolute clock clamps applied to the resolved sunrise/sunset anchors (after event selection and offset) before the daylight window is synthesized. They are not equivalent to `daylight_min/max` or ramp limits — they constrain the anchor times directly. Useful at high latitudes where the sun comes up at 03:00 in summer or never rises in winter. Leave empty to always follow the sun. The flow rejects an `earliest_*` that is not strictly before its `latest_*`.

### Color temperature curve (`color_mode`)

| Value | Behavior |
|---|---|
| `circadian` | **Default.** Color temperature follows a linear ramp from warm at civil dawn to cool at sunrise, holds cool through the day, then ramps back to warm from sunset to civil dusk. |
| `elevation` | Color temperature tracks the sun's true elevation angle (legacy behavior). |

The default is `circadian` for both new and existing controllers. Existing controllers that do not have `color_mode` in their stored options will automatically use `circadian` on next load — no manual migration needed.

## Daylight control

These settings shape the synthesized daylight window that drives adaptation. The window is computed from the resolved sunrise/sunset anchors (after applying earliest/latest clamps) and then used as the authoritative source for brightness and color temperature curves.

| Option | Type | Default | Description |
|---|---|---|---|
| **Minimum daylight duration** (`daylight_min`) | duration | `8h` | Shortest total sunrise→sunset daylight AL will synthesize, centered on solar noon. |
| **Maximum daylight duration** (`daylight_max`) | duration | `16h` | Longest total daylight AL will synthesize. |
| **Minimum morning ramp** (`morning_ramp_min`) | duration | `20m` | Shortest dawn→sunrise ramp. |
| **Maximum morning ramp** (`morning_ramp_max`) | duration | `1h 30m` | Longest dawn→sunrise ramp. |
| **Minimum evening ramp** (`evening_ramp_min`) | duration | `1h` | Shortest sunset→dusk ramp. |
| **Maximum evening ramp** (`evening_ramp_max`) | duration | `4h` | Longest sunset→dusk ramp. |

How the three layers interact:

1. **earliest/latest clamps** — applied first, constraining the resolved sunrise/sunset anchor times.
2. **daylight_min/max** — cap the total synthesized sunrise→sunset daylight duration centered on solar noon. On very short winter days the window is expanded to `daylight_min`; on very long summer days it is capped at `daylight_max`.
3. **ramp min/max** — cap the synthesized dawn→sunrise (morning) and sunset→dusk (evening) ramp lengths within the daylight window.

The resulting daylight window (effective dawn, sunrise, sunset, dusk) then drives all adaptation: sun position, circadian brightness ramps, and circadian color temperature ramps.

## Sleep mode

| Option | Type | Default | Description |
|---|---|---|---|
| **Sleep color temperature** (`sleep_color_temp`) | int (K) | `1000` | Color used while [Sleep mode](../sleep-mode/) is active. |
| **Sleep brightness** (`sleep_brightness`) | int (1-100 %) | `1` | Brightness used while sleep mode is active. |

## Updates

| Option | Type | Default | Description |
|---|---|---|---|
| **Transition duration** (`transition`) | int (s) | `45` | How long lights take to blend to new values. Higher = smoother but slower. |
| **Sleep-mode toggle transition** (`sleep_transition`) | int (s) | `10` | Transition applied **only when sleep mode is toggled on or off**. Kept short so the toggle feels responsive. |
| **Update interval** (`interval`) | int (s) | `90` | How often AL recalculates and pushes values to lights that are on. Lower = more precise tracking, higher CPU. |

:::tip
Keep `transition` ≤ `interval`. If transitions are longer than the interval, consecutive commands overlap and lights may appear to jitter.
:::

## Defaults at a glance

```yaml
adapt_mode: adapt_partial
room_color_normalization: false
min_color_temp: 2700        # warmest, used at night
max_color_temp: 6500        # coolest, used at solar noon
min_brightness: 1
max_brightness: 100
brightness_mode: natural
color_mode: circadian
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
sleep_color_temp: 1000
sleep_brightness: 1
transition: 45
sleep_transition: 10
interval: 90
```

## What is *not* configurable on the controller

These behaviors are controlled per-light, not on the controller:

- **Control mode (workaround):** see [Light customization](../light-customization/#control-mode).
- **Per-light range overrides:** see [Light customization](../light-customization/#overrides).
- **Per-light manual-control mode:** override only for one light; the controller default applies otherwise.
