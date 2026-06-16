---
title: Migrating from Adaptive Lighting
description: How Adaptive Lighting Redux differs from the original Adaptive Lighting integration.
---

Adaptive Lighting Redux is a from-scratch alternative. It is **not** a drop-in replacement for the original [Adaptive Lighting](https://github.com/basnijholt/adaptive-lighting) integration. There is no automated migration path; the configuration model is different and the entity ids do not match.

If the original Adaptive Lighting integration works for you, there is no urgent reason to switch. Redux exists for users who hit one of these problems:

- Visible "two-step" turn-on (light comes on at last value, then snaps to adaptive value).
- Heavy CPU/event-loop load with many lights.
- Confusing manual-control behavior across automations.

## Side-by-side concept map

| Original Adaptive Lighting | Adaptive Lighting Redux |
|---|---|
| One config entry per "switch group" of lights | One config entry per **controller** (global settings) plus one config **subentry** per light |
| Lights configured via YAML or the options flow | Lights added via the controller device page → **Add light** |
| `switch.adaptive_lighting_<name>` (master) | `switch.alx_<controller>` (master) |
| `switch.adaptive_lighting_sleep_mode_<name>` | `switch.alx_<controller>_sleep_mode` |
| `switch.adaptive_lighting_adapt_brightness_<name>` | Per-light: `switch.alx_<light>` (full enable/disable; brightness/color split is automatic via manual-control detection) |
| `sensor.adaptive_lighting_<name>` (single sensor with attributes) | `sensor.alx_<light>` (one per attached light, with state values like `adapting_all` / `paused` / `unsupported`) |
| `apply`, `change_switch_settings`, `set_manual_control` services | `set_manual_control` and `set_schedule`. Settings live on the controller config entry — change them in the UI. |
| Sunrise/sunset offsets in seconds | Offsets in minutes; choice of 18 solar event anchors per side (dawn, civil/nautical/astronomical twilight, blue/golden hour, visible sunrise/sunset) |
| Curve: linear, with separate min/max thresholds | Single circadian curve with smooth ramps anchored on the daily cycle |
| Manual control reset by `manual_control: false` service call | Manual control resets automatically when a light turns off, **or** via `set_manual_control` |
| Adapts on a fixed interval, plus on state change | **Push-based**: values injected at `light.turn_on` time via service-call interception; periodic refresh handles already-on lights |

## Recommended migration

1. Install Adaptive Lighting Redux alongside the original Adaptive Lighting integration. They do not conflict at the integration level.
2. For each original Adaptive Lighting switch group, create one Redux controller with equivalent settings. See [Controllers](/ha-adaptive-lighting-redux/guides/controllers/) for every option.
3. For each light in that group, attach it to the new controller via **Add light**. Do **not** attach it to two integrations simultaneously — both will fight over `light.turn_on`.
4. Disable or remove the original Adaptive Lighting entry for that light group.
5. Repeat per group.

Move automations off the old `switch.adaptive_lighting_*` entities to the new `switch.alx_*` entities. The `set_manual_control` service signature is similar but takes `controller_id` (a config-entry id) rather than `entity_id` of the master switch.

## Things that look the same but are not

- **"Sleep mode"** in Redux is per-light state (each attached light has its own sleep flag), but the controller-level sleep switch toggles all of them at once. Upstream's sleep mode is per switch group.
- **Manual control** in Redux tracks brightness and color separately. Manually dimming a light pauses only brightness adaptation; color continues. Upstream pauses everything.
- **No transitions service.** Redux does not have an `apply` or `manual_control: true → false` shortcut beyond `set_manual_control`. Toggling the light off and back on is the canonical "reset" operation.
