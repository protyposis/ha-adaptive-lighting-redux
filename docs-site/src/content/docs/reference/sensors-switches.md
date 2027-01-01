---
title: Sensors, switches & intensity
description: Entities Adaptive Lighting Redux creates per controller and per light.
---

Each controller and each attached light produces a small set of entities you can use in dashboards and automations.

## Per controller

### `switch.alx_<controller>` — master enable

Disabling this switch pauses adaptation for **every** light attached to the controller. Tick events still fire, but no `light.turn_on` calls are issued and the interceptor stops injecting adaptive values. State is restored across HA restarts.

### `switch.alx_<controller>_sleep_mode` — sleep mode toggle

Toggles sleep mode for every attached light at once.

### Diagnostic sensors

Two additional sensors are created for every controller. They are disabled by default and must be enabled individually in Home Assistant if you want to see them.

Both sensors become unavailable when the controller suspends adaptation because it cannot calculate solar geometry. They report fresh values after it resumes.

| Sensor | Unit | What it shows |
|---|---|---|
| **Adaptation brightness** | `%` | The shared brightness percentage the controller computed for the current moment, before per-light overrides and sleep mode are applied. |
| **Adaptation color temperature** | `K` | The shared color temperature the controller computed for the current moment, before per-light overrides, sleep mode, and room clamping are applied. |

- **On** when at least one attached light has its sleep flag set.
- Turning it on calls `set_sleep_mode(entity, True)` for every attached light.
- Turning it off calls `set_sleep_mode(entity, False)` for every attached light.

See the [sleep mode guide](/ha-adaptive-lighting-redux/guides/sleep-mode/) for the values applied during sleep.

## Per light

### Adaptive lighting intensity

Each attached light has a **number** slider from 0% to 100%. Home Assistant restores its value after a restart. Adjusting it updates an enabled light immediately if it’s on. An off light stays off and uses the new value on its next adaptive turn-on. Use [Set intensity](../services/#adaptive_lighting_reduxset_intensity) to adjust a whole room or controller at once.

Intensity changes only brightness. Color temperature keeps following its own schedule.

- **100%** (default) follows the normal brightness curve, including this light’s overrides.
- **0%** holds the light at its minimum brightness. It keeps the light on.

ALX applies intensity **after per-light overrides**. At **50% intensity**, a light with a 20–80% range follows a 20–50% curve. A target of 40% becomes 30%. The light still brightens and dims throughout both ramps. Equal brightness limits keep brightness fixed.

Manual locks and sleep targets take priority. Room matching and hardware limits still apply.

If you’re migrating from Adaptive Lighting, its profile dial adjusts both brightness and color, stops at 100% and uses `intensity_floor` to select minimum or sleep values. Redux uses each attached light’s minimum brightness as its floor. Sleep values apply only in sleep mode.

### `switch.alx_<light>` — per-light enable

Disabling this switch pauses adaptation for that one light only. The controller's switch overrides this — both must be on for adaptation to run.

The `intensity` attribute shows the light’s [intensity slider](#adaptive-lighting-intensity) value as a percentage from 0 to 100, even when the light is off. For example, `{{ state_attr('switch.alx_bedside', 'intensity') }}` reads the setting in a Home Assistant template.

### `sensor.alx_<light>` — adaptation status

Diagnostic sensor showing what the integration is currently doing for this light. Home Assistant exposes the following states as options for automations:

| State | Meaning |
|---|---|
| `adapting_all` | Brightness and color temperature are both being driven by the controller. |
| `adapting_brightness` | Only brightness is being adapted (color manually overridden, or light has no CT support). |
| `adapting_color` | Only color temperature is being adapted (brightness manually overridden, or light has no brightness support). |
| `paused` | Both attributes are manually overridden; the integration is leaving the light alone until it is turned off and back on, or until you call `set_manual_control` with `false`. |
| `idle` | The light is currently off. |
| `disabled` | Either the controller switch or this light's switch is off. |
| `suspended` | The controller paused adaptation because solar geometry is unavailable. Adaptation resumes automatically when location or solar-event data is available again. |
| `unsupported` | The light is on/off only — nothing to adapt. |

This sensor is unavailable when Home Assistant has no state for the underlying light or reports the light as unavailable. The integration logs one message when the light becomes unavailable and one when it recovers.

:::note[Sleep mode is part of `adapting_*`]
When sleep mode is active, the sensor still reports `adapting_all` (or `adapting_brightness` / `adapting_color`). This is intentional: `adapting_*` means **the adaptation engine is in control of the light**, regardless of whether it is targeting the daytime sun curve or the configured sleep values. Sleep mode changes **what** the engine targets, not **whether** the engine is in control. The opposite of `adapting_*` is `paused` (you have taken manual control), not "sleeping".

To check whether sleep mode is currently active for a light, read the `sleep_mode` attribute, or look for a `sleep_mode` entry in the `adjustments` attribute.
:::

#### Attributes

| Attribute | Description |
|---|---|
| `sleep_mode` | `true` if sleep mode is active for this light. |
| `brightness_manual` | `true` if brightness has been manually set since the last off → on transition. |
| `color_manual` | `true` if color has been manually set since the last off → on transition. |
| `control_mode` | The control mode you configured (`standard`, `auto`, `tradfri`, `tradfri_z2m`, `kajplats`). |
| `control_mode_resolved` | The control mode actually in effect after `auto` resolution. |
| `adaptive_brightness_pct` | The brightness percentage produced by the sun curve for this light, after per-light min/max brightness overrides are baked into the curve. This is the raw target *before* sleep mode and the room color clamp. |
| `adaptive_color_temp_kelvin` | The color temperature produced by the sun curve for this light, after per-light min/max color-temp overrides. Raw target *before* sleep mode and the room color clamp. |
| `applied_brightness` | The brightness value (0-255) actually sent to the light on the last adaptation. Reflects sleep mode and any suppression. Cleared when the light turns off. |
| `applied_color_temp_kelvin` | The kelvin value actually sent to the light on the last adaptation. Reflects sleep mode, the room color clamp, and any suppression. |
| `applied_rgb_color` | The RGB triple actually sent, when the light is driven via RGB rather than native color temperature. |
| `adjustments` | Ordered list of post-adaptive transformations applied to turn `adaptive_*` into `applied_*`. The string `"none"` when the curve output went out unchanged. See [Adjustments](#adjustments) below. |
| `overrides` | Object listing only the per-light overrides that are currently set (`min_brightness`, `max_brightness`, `min_color_temp`, `max_color_temp`, `adapt_mode`). The string `"none"` when the light inherits all settings from the controller. These overrides shape the `adaptive_*` curve itself; they never appear in `adjustments` because they are pre-adaptive. |
| `current_brightness`, `current_color_temp_kelvin`, `current_hs_color`, `current_rgb_color`, `current_xy_color` | Mirrored from the underlying light's state, when present. |

#### Adjustments

`adjustments` lists, in execution order, every transformation applied between `adaptive_*` and `applied_*`. It is the string `"none"` when the curve output was sent through verbatim. Possible steps:

| Step | Payload | Meaning |
|---|---|---|
| `sleep_mode` | `brightness_pct`, `color_temp_kelvin` | Sleep mode is active for this light: brightness and CT were replaced by the controller's configured sleep values *before* the room clamp ran. |
| `room_color_clamp` | `min_kelvin`, `max_kelvin` | Room color normalization narrowed the kelvin range for this light. The applied kelvin was clamped into this interval. |
| `brightness_suppressed` | `reason` (`manual_control` or `adapt_mode_none`) | Brightness was not sent to the light. `manual_control` means the user set brightness manually under `adapt_partial`; `adapt_mode_none` means adaptation is fully paused for this light. |
| `color_suppressed` | `reason` (`manual_control` or `adapt_mode_none`) | Same as above for color/CT. |

Reading the attributes for a single light tells you, at a glance, **why** it ended up at its current values:

- `adaptive_*` shows what the curve wanted for *this* light (post-override curve, pre-sleep, pre-clamp).
- `adjustments` shows the ordered transformations the integration applied next.
- `applied_*` shows what actually went out.
- A divergence between `adaptive_*` and `applied_*` is fully explained by the entries in `adjustments`. If `adjustments` is `"none"` and the values still differ, that's a bug — file an issue.
- A divergence between `applied_*` and `current_*` means the bulb itself rounded, debounced, or rejected the value.

The sensor updates push-only — it subscribes to dispatcher events (`LightStateChanged`, `SleepModeChanged`, `ConfigUpdated`, `ControllerConfigUpdated`, `ControllerSuspensionChanged`) and never polls.
