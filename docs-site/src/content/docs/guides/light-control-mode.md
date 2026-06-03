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
IKEA Tradfri firmware has two quirks: it cannot transition brightness and color in a single command (when both attributes transition together, brightness switches instantly and only the color transitions), and it ignores commands while a color transition is in progress. In this mode:
- Transitions on periodic refreshes are disabled (sent as 0 seconds), so the firmware never enters the unresponsive color-transition state.
- The off-to-on path with both brightness and color uses a two-step sequence: turn the light on at minimum brightness with the target color (transition=0), then transition brightness up to the target. The light appears to turn on directly at the desired color and fade in.
- If the off-to-on patch contains only brightness or only color, a single command with the requested transition is enough — the brightness/color-transition bug needs both attributes present to fire.

### IKEA Tradfri (Zigbee2MQTT) (`tradfri_z2m`)
Zigbee2MQTT version 2.4.0 and later includes internal logic to manage Tradfri transitions. This mode:
- On periodic refresh, splits the update into two sequential commands (brightness then color), each with half the requested transition, so total wall time matches the request.
- On the off-to-on path with both brightness and color, uses the same two-step sequence as canonical Tradfri (turn on at minimum brightness with the target color, then ramp brightness).
- This results in a smooth, synchronized fade on modern Z2M setups.

### IKEA Kajplats (`kajplats`)
Certain IKEA bulbs (like the Kajplats series) have a bug where they may turn on at the correct brightness but with the *previous* color temperature. For non-instant initial turn-on with color changes, this mode:
1.  Starts the brightness ramp to the target.
2.  Immediately overlays the target color temperature with a zero-second transition while the brightness ramp continues.

On periodic refreshes, it uses a split `T/2 + T/2` sequence to keep the light updated without glitching.

## Verifying the mode

You can see which mode was ultimately selected by checking the attributes of the status sensor for your light (`sensor.alx_<light>`). The `control_mode_resolved` attribute will show the active workaround.
