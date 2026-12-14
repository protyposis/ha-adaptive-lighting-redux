---
title: Light customization
description: Per-light overrides and control modes.
---

You can set overrides for each light attached to a controller. These take precedence over the controller's defaults. You can also pick a per-light **control mode** for hardware quirks. Open the controller's device page and click the three-dot menu next to the light to **Reconfigure** it.

The light’s device page stays under the integration that owns it. The Adaptive Lighting controller still manages the light.

The reconfiguration dialog is divided into six sections.

## Light

This section identifies the entity being controlled.

| Option | Description |
|---|---|
| **Light** (`light_entity_id`) | The Home Assistant light entity ID. |

## Control mode

This section selects how the adaptation talks to the specific hardware.

| Option | Default | Description |
|---|---|---|
| **Control mode** (`workaround`) | `Auto-detect` | Hardware-specific communication logic. See [Control modes](../light-control-mode/) for the full list of supported workarounds. |

## When you adjust this light manually

This section overrides how the controller responds to manual changes for this specific light.

| Option | Default | Description |
|---|---|---|
| **When you adjust this light manually…** (`override_adapt_mode`) | `Use controller setting` | Overrides the controller's manual-control behavior for this light only. See [Manual control](../manual-control/) for the available modes. |

## Brightness adaptation

Each override replaces the corresponding endpoint of this light's daily curve. For example, with a controller minimum of 15 % and a light minimum of 5 %, the light targets 5 % at night and ramps from there. Leave an endpoint unset to inherit it from the controller. The same rules apply to the night and midday color temperatures.

If an override crosses the inherited endpoint, the curve stays at the override value. If both endpoints are overridden and the minimum is higher than the maximum, the curve stays at the maximum.

| Option | Default | Description |
|---|---|---|
| **Minimum brightness** | `None` | Per-light floor (1-100 %). Overrides the controller's minimum brightness. |
| **Maximum brightness** | `None` | Per-light ceiling (1-100 %). Overrides the controller's maximum brightness. |

## Color adaptation

| Option | Default | Description |
|---|---|---|
| **Night color temperature (K)** | `None` | Per-light warmest temperature. Overrides the controller's night color temperature. |
| **Midday color temperature (K)** | `None` | Per-light coolest temperature. Overrides the controller's midday color temperature. |

## Turn-on behavior

| Option | Default | Description |
|---|---|---|
| **Override controller** | `false` | When checked, the turn-on transition value below is used for this light. When unchecked, the controller's turn-on transition applies regardless of the value below. |
| **Turn-on transition (s)** | `Use light's default` | Transition duration when this light is turned on. Only used when Override controller is checked. Leave empty to use the light's default (no special turn-on transition). See [Turn-on behavior](../controllers/#turn-on-behavior). |

### Common use cases

- **Bedside lamp:** override the maximum brightness to e.g. 60 % so the room never goes blindingly bright, even at midday.
- **Bulb with limited gamut:** override the warmest/coolest temperatures to match what the bulb can actually produce. Lights are still clamped by their reported `min_color_temp_kelvin`/`max_color_temp_kelvin` capabilities, but the override prevents the adaptation from even asking for unreachable values.
- **Reading nook on a smart-home controller:** set the manual adjust mode to `Pause all adaptation` so any manual change is locked in until you toggle it off and back on.

## Capability detection

The adaptation engine reads each light's `supported_color_modes` to decide what to send:

| Capability | Behavior |
|---|---|
| Supports brightness | Brightness is adapted. |
| Supports `color_temp` | Color temperature is adapted. |
| On/off only | The light is **skipped**. The status sensor reads `unsupported`. |

Capabilities are cached and refreshed on every state change. A `None`/missing `supported_color_modes` is treated as on/off-only.

## Lights you cannot attach

- **Light groups.** Reconfigure only accepts individual lights. To attach a light group, use **Add lights**, which [attaches each group member individually](../light-groups/).
- **Lights already attached to a controller.** Each light can be attached only once. To move it to a different controller, remove it from its current controller first.
