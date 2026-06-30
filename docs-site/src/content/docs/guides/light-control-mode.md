---
title: Control modes
description: Hardware workarounds and compatibility settings.
---

The **Control mode** (internally `workaround`) defines how the adaptation communicates with your light's firmware. While most lights work perfectly with standard commands, some hardware (notably IKEA Tradfri) has quirks that require specialized handling to avoid flickering, ignored commands, or stuck colors.

## Selection

You can set the control mode when adding a light or by reconfiguring an existing light subentry.

| Mode | Internal value | Description |
|---|---|---|
| **Auto-detect (recommended)** | `auto` | **Default.** Automatically selects the best mode by inspecting the light's manufacturer and model. |
| **Default** | `none` | Standard Home Assistant behavior. Sends brightness, color, and transition in a single service call. |
| **IKEA Tradfri** | `tradfri` | For IKEA bulbs that cannot handle simultaneous brightness and color transitions. |
| **IKEA Tradfri (Zigbee2MQTT)** | `tradfri_z2m` | Optimized for Tradfri bulbs connected via Zigbee2MQTT 2.4.0+. |
| **IKEA Kajplats** | `kajplats` | For IKEA bulbs that get "stuck" on previous colors during turn-on. |

## Detailed behavior

### Auto-detect (`auto`)
This is the recommended setting for almost all users. The adaptation inspects the Home Assistant device registry to identify the hardware:
- If the manufacturer is **IKEA** and the model contains **Tradfri**, it picks `tradfri_z2m` (if using the MQTT integration) or `tradfri` (otherwise).
- If the model contains **Kajplats**, it picks `kajplats`.
- Otherwise, it falls back to `none`.

### IKEA Tradfri (`tradfri`)
IKEA Tradfri firmware has two quirks: it cannot transition brightness and color in parallel (Zigbee bridges work around this by switching brightness instantly and only transitioning the color when a single command targets both), and it ignores commands while a color transition is in progress. In this mode:
- The off-to-on path with both brightness and color splits the transition into two sequential `light.turn_on` commands (brightness first, then color), each with half the requested transition and a small safety delay between them. Total wall time stays approximately equal to the requested transition. This avoids the parallel-transition bug on bulbs where the minimum-brightness precursor used by other workarounds does not work correctly.
- If the off-to-on patch contains only brightness or only color, a single command with the requested transition is enough — the parallel-transition bug needs both attributes present to fire.
- When the user explicitly requests `transition=0` on turn-on, the split is skipped and brightness + color are set with one call.
- Periodic refreshes (already-on adaptation) are applied instantly with `transition=0` so the firmware never enters the unresponsive color-transition state. This requires a short refresh rate to avoid visible stepping as the sun moves.

Reference: [Adaptive Lighting PR #614](https://github.com/basnijholt/adaptive-lighting/pull/614).

### IKEA Tradfri (Zigbee2MQTT) (`tradfri_z2m`)
Zigbee2MQTT version 2.4.0 and later includes an unfreeze fix that prevents Tradfri from ignoring commands during color transitions, so the workaround can be relaxed — color transitions are allowed, but brightness and color still must not transition together. This mode:
- On the off-to-on path with both brightness and color, uses the same split sequence as canonical Tradfri (brightness then color, each with half the requested transition plus a small safety delay).
- On periodic refresh, splits the update into two sequential commands (brightness then color), each with half the requested transition plus a small safety delay between them, so total wall time still matches the requested transition.

For Zigbee2MQTT lights that have `color_options.execute_if_off` enabled, Adaptive Lighting Redux can take advantage of this setting to send the adaptive color temperature while the bulb is still off, then turn it on with brightness only. This produces a cleaner turn-on transition without visible color changes. To benefit from this optimization, you must enable `execute_if_off` in Zigbee2MQTT for each light. If the setting is not enabled, the standard split sequence is used instead. The Zigbee2MQTT color options sensor must be present for this feature.

The following models are known to not support setting color while off, so the `execute_if_off` optimization is automatically skipped for them while the rest of the `tradfri_z2m` behavior (including the smoother split-transition refresh) is preserved: `LED1733G7`, `LED1835C6`, `LED1545G12`, `LED1537R6`, `LED1739R5`.

References: [zigbee-herdsman-converters PR #9273](https://github.com/Koenkk/zigbee-herdsman-converters/pull/9273) · [zigbee2mqtt discussion #27325](https://github.com/Koenkk/zigbee2mqtt/discussions/27325).

### IKEA Kajplats (`kajplats`)
IKEA Kajplats LED bulbs (e.g. LED2408G10) have a firmware bug where a turn-on transition that changes both color and brightness leaves the color stuck on the previous value while reporting the new color as applied. In this mode:
- On non-instant off-to-on, the brightness ramp to the target starts first, then the target color is overlaid with `transition=0` while the brightness ramp continues — this forces the color to actually settle.
- When the user explicitly requests `transition=0` on turn-on, brightness and color are set with one call.
- On periodic refresh, uses the same split `T/2 + T/2` sequence as `tradfri_z2m` to avoid the stuck-color bug.

Reference: [zigbee2mqtt discussion #27325 (Kajplats comment)](https://github.com/Koenkk/zigbee2mqtt/discussions/27325#discussioncomment-15506600).

## Verifying the mode

You can see which mode was ultimately selected by checking the attributes of the status sensor for your light (`sensor.alx_<light>`). The `control_mode_resolved` attribute will show the active workaround.
