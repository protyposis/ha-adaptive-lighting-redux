---
title: Brightness adaptation
description: How brightness is interpolated through the day.
---

Adaptive Lighting Redux adjusts the brightness of your lights throughout the day to match your natural rhythm. It uses a synthesized [Daily cycle](../daily-cycle/) to determine when to ramp up, stay bright, and ramp down.

## Settings

Open **Settings → Devices & Services → Adaptive Lighting Redux → \<controller\> → Configure → Brightness adaptation** to adjust these values.

| Option | Default | Description |
|---|---|---|
| **Minimum brightness** (`min_brightness`) | `15 %` | The lowest brightness the adaptation will set (at night). |
| **Maximum brightness** (`max_brightness`) | `100 %` | The highest brightness the adaptation will set (at midday). |

## Curve shape

Brightness uses a circadian curve: it sits at `min_brightness` through the night, ramps smoothly up between morning dawn and sunrise, holds at `max_brightness` through the day, and ramps smoothly back down between sunset and dusk. The ramp uses a `smoothstep` function so transitions start and end gently rather than as a hard step.

See the [Brightness curve](../visualizations/) page for worked scenarios at different latitudes and seasons.

## Adaptation Logic

The brightness value is calculated by the engine based on the current progress through the day. If you have [Sleep mode](../sleep-mode/) enabled, the engine ignores the curve and applies the configured `sleep_brightness` instead.

The calculated percentage is converted to the standard Home Assistant brightness range (1–255) before being sent to your lights.
