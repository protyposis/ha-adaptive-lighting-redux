---
title: Light customization
description: Per-light overrides and control modes.
---

Each light attached to a controller is a **subentry**. You can set per-light overrides that take precedence over the controller's defaults, and you can pick a per-light **control mode** for hardware quirks. Open the controller's device page and click the three-dot menu next to a light subentry to **Reconfigure** it.

## Control mode

The control mode (internally `workaround`) selects how Adaptive Lighting talks to a specific light's firmware. This is **independent** of the Zigbee gateway you use (Z2M, ZHA, deCONZ, …); it addresses limitations inside the bulb itself.

| Mode | Internal value | When to use |
|---|---|---|
| **Auto-detect (recommended)** | `auto` | Default. Picks the best mode based on the light's manufacturer, model, and originating integration. |
| **Default** | `none` | Standard `light.turn_on` with brightness, color, and transition in one call. Suitable for most lights. |
| **IKEA Tradfri** | `tradfri` | IKEA Tradfri bulbs cannot transition brightness and color in parallel and ignore commands during color transitions. This mode sends commands without transitions and works with all Zigbee bridges. Pair with a short [update interval](../controllers/#updates) (≈30 s) so changes still look gradual. |
| **IKEA Tradfri (Zigbee2MQTT 2.4.0+)** | `tradfri_z2m` | Same Tradfri firmware quirk, but splits updates into two sequential commands so both transition smoothly. Relies on a Z2M ≥ 2.4.0 workaround that prevents ignored commands. |
| **IKEA Kajplats** | `kajplats` | IKEA bulbs with `KAJPLATS` in the model can get color stuck on the previous value after a combined brightness+color turn-on. Auto-detect uses IKEA manufacturer + model containing `KAJPLATS`. This mode sends a three-call sequence on the initial turn-on (snap brightness to 1, snap color, then ramp brightness) and uses sequential split updates (`T/2 + T/2`) on refresh. See [discussion](https://github.com/Koenkk/zigbee2mqtt/discussions/27325#discussioncomment-15506600). |

### How auto-detect works

Auto-detect inspects the entity's device-registry entry. If the **manufacturer** or **model** contains both `ikea` and `tradfri`, it selects:

- `tradfri_z2m` when the entity originates from the `mqtt` integration (i.e. Zigbee2MQTT), or
- `tradfri` otherwise.

For all other lights, auto-detect resolves to `none` (Default). The resolved mode is exposed via `sensor.alx_<light>` as the `control_mode_resolved` attribute — useful for confirming the auto-detection result without changing settings.

## Overrides

Every range option that exists on the controller can be overridden per-light. Leaving an override empty makes that light follow the controller value.

| Option | Internal key | Effect |
|---|---|---|
| **Night color temperature (K)** | `override_min_color_temp` | Per-light warmest temperature. |
| **Midday color temperature (K)** | `override_max_color_temp` | Per-light coolest temperature. |
| **Minimum brightness** | `override_min_brightness` | Per-light floor (1-100 %). |
| **Maximum brightness** | `override_max_brightness` | Per-light ceiling (1-100 %). |
| **When you adjust this light manually…** | `override_adapt_mode` | Per-light manual-control behavior. See [Manual control](../manual-control/). |

### Common use cases

- **Bedside lamp:** override the maximum brightness to e.g. 60 % so the room never goes blindingly bright, even at midday.
- **Bulb with limited gamut:** override the warmest/coolest temperatures to match what the bulb can actually produce. Lights are still clamped by their reported `min_color_temp_kelvin`/`max_color_temp_kelvin` capabilities, but the override prevents AL from even asking for unreachable values.
- **Reading nook on a smart-home controller:** set `override_adapt_mode: adapt_none` so any manual change is locked in until you toggle it off and back on.

## Capability detection

Adaptive Lighting reads each light's `supported_color_modes` to decide what to send:

| Capability | Behavior |
|---|---|
| Supports brightness | Brightness is adapted. |
| Supports `color_temp` | Color temperature is adapted. |
| On/off only | The light is **skipped**. The status sensor reads `unsupported`. |

Capabilities are cached and refreshed on every state change. A `None`/missing `supported_color_modes` is treated as on/off-only.

## Lights you cannot attach

- **Light groups.** The flow rejects `light` entities that are themselves groups (with the error *"You tried to add a light group, which is not supported"*) and instead [auto-splits](../light-groups/) them into per-member subentries during the **Add lights** flow.
- **Lights already attached to another controller.** A light can only belong to one controller at a time. Reconfigure or delete the existing subentry first.
