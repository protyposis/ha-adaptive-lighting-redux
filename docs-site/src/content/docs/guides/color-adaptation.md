---
title: Color adaptation
description: Color temperature curves and behavior.
---

Adaptive Lighting Redux adjusts the color temperature of your lights to follow the natural shift from warm, amber light at night to cool, white light during the day.

## Settings

Open **Settings → Devices & Services → Adaptive Lighting Redux → \<controller\> → Configure → Color adaptation** to adjust these values.

| Option | Default | Description |
|---|---|---|
| **Night color temperature** (`min_color_temp`) | `2700 K` | Warmest (most amber) color used at night. Typical: 1800–2700 K. |
| **Midday color temperature** (`max_color_temp`) | `6500 K` | Coolest (most white) color used at midday. Typical: 5000–6500 K. |

## Curve shape

The color temperature follows the synthesized [Daily cycle](../daily-cycle/) schedule. It performs a linear ramp from `min_color_temp` (at Effective Dawn) to `max_color_temp` (at Effective Sunrise), holds that cool temperature throughout the day, and then ramps back down to warm (from Effective Sunset to Effective Dusk).

For lights that support color temperature natively and report a range, Redux clamps the final adaptive request to that light's range. This also applies in Sleep mode and leaves the controller's temperature settings available to other lights.

## Room color normalization

If you enable **Match colors across lights in the same room** (`room_color_normalization`) in the [General settings](../controllers/#general), the adaptation engine applies an additional step:

1.  It calculates the target color temperature for each light.
2.  It identifies all lights in the same Home Assistant **area**.
3.  It finds the "intersection" of what all lights in that area can support.
4.  It clamps every light in that room to a shared temperature that everyone can reach.

This prevents the "rainbow effect" in rooms with mixed bulbs where one bulb can hit 2000 K but its neighbor can only reach 2700 K.

## Sleep mode

When [Sleep mode](../sleep-mode/) is active, the color temperature curve is ignored, and the configured `sleep_color_temp` is applied instead. This is typically set to a very warm value (e.g., 1000 K) to minimize blue light exposure at night.
