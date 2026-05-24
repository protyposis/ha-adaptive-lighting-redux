---
title: Brightness adaptation
description: Curves and modes for brightness transitions.
---

Adaptive Lighting Redux adjusts the brightness of your lights throughout the day to match your natural rhythm. It uses a synthesized [Daily cycle](../daily-cycle/) to determine when to ramp up, stay bright, and ramp down.

## Settings

Open **Settings → Devices & Services → Adaptive Lighting Redux → \<controller\> → Configure → Brightness adaptation** to adjust these values.

| Option | Default | Description |
|---|---|---|
| **Minimum brightness** (`min_brightness`) | `1 %` | The lowest brightness the adaptation will set (at night). |
| **Maximum brightness** (`max_brightness`) | `100 %` | The highest brightness the adaptation will set (at midday). |
| **Brightness curve** (`brightness_mode`) | `natural` | The mathematical shape of the brightness transition. |

## Brightness modes

The **Brightness curve** determines how the adaptation interpolates between your minimum and maximum brightness values as the sun moves.

### Natural (`natural`)
**Default.** This mode provides a linear ramp during the twilight hours (between dawn/sunrise and sunset/dusk) and maintains the `max_brightness` as a flat plateau throughout the entire day. It is designed to feel intuitive: lights are dim at night, brighten as you wake up, and stay at full power until the sun starts to set.

### Linear (`linear`)
Brightness is directly proportional to the sun's position throughout the entire daylight window. It peaks exactly at solar noon and immediately begins a gradual decline. Unlike `natural`, there is no midday plateau.

### S-curve (`tanh`)
Uses a hyperbolic tangent function to create a smooth S-shaped transition. The brightness changes very slowly near the night and day extremes and moves most rapidly in the middle of the ramp. This creates a very "soft" feel to the transitions.

### Circadian (`circadian`)
Similar to `natural`, this mode maintains a flat plateau during the day but uses a `smoothstep` function for the twilight ramps. This results in a curve that starts and ends its transitions very gently, minimizing the "step" effect when lights first begin to brighten or dim.

## Visualization

For a side-by-side comparison of how these curves look over a 24-hour period, see the [Visualizations](../visualizations/) page.

## Adaptation Logic

The brightness value is calculated by the engine based on the current progress through the day. If you have [Sleep mode](../sleep-mode/) enabled, the engine ignores the curve and applies the configured `sleep_brightness` instead.

The calculated percentage is converted to the standard Home Assistant brightness range (1–255) before being sent to your lights.
