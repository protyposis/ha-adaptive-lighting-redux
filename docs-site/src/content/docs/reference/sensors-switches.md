---
title: Sensors & switches
description: Entities Adaptive Lighting Redux creates per controller and per light.
---

Each controller and each attached light produces a small set of entities you can use in dashboards and automations.

## Per controller

### `switch.alx_<controller>` — master enable

Disabling this switch pauses adaptation for **every** light attached to the controller. Tick events still fire, but no `light.turn_on` calls are issued and the interceptor stops injecting adaptive values. State is restored across HA restarts.

### `switch.alx_<controller>_sleep_mode` — sleep mode toggle

Toggles sleep mode for every attached light at once.

- **On** when at least one attached light has its sleep flag set.
- Turning it on calls `set_sleep_mode(entity, True)` for every attached light.
- Turning it off calls `set_sleep_mode(entity, False)` for every attached light.

See the [sleep mode guide](/adaptive-lighting-redux/guides/sleep-mode/) for the values applied during sleep.

## Per light

### `switch.alx_<light>` — per-light enable

Disabling this switch pauses adaptation for that one light only. The controller's switch overrides this — both must be on for adaptation to run.

### `sensor.alx_<light>` — adaptation status

Diagnostic sensor showing what the integration is currently doing for this light. The state is one of:

| State | Meaning |
|---|---|
| `adapting_all` | Brightness and color temperature are both being driven by the controller. |
| `adapting_brightness` | Only brightness is being adapted (color manually overridden, or light has no CT support). |
| `adapting_color` | Only color temperature is being adapted (brightness manually overridden, or light has no brightness support). |
| `paused` | Both attributes are manually overridden; the integration is leaving the light alone until it is turned off and back on, or until you call `set_manual_control` with `false`. |
| `idle` | The light is currently off. |
| `disabled` | Either the controller switch or this light's switch is off. |
| `unsupported` | The light is on/off only — nothing to adapt. |

#### Attributes

| Attribute | Description |
|---|---|
| `sleep_mode` | `true` if sleep mode is active for this light. |
| `brightness_manual` | `true` if brightness has been manually set since the last off → on transition. |
| `color_manual` | `true` if color has been manually set since the last off → on transition. |
| `control_mode` | The control mode you configured (`standard`, `auto`, `tradfri`, `tradfri_z2m`). |
| `control_mode_resolved` | The control mode actually in effect after `auto` resolution. |
| `current_brightness`, `current_color_temp_kelvin`, `current_hs_color`, `current_rgb_color`, `current_xy_color` | Mirrored from the underlying light's state, when present. |

The sensor updates push-only — it subscribes to dispatcher events (`LightStateChanged`, `SleepModeChanged`, `ConfigUpdated`, `ControllerConfigUpdated`) and never polls.
