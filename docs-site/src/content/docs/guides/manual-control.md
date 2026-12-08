---
title: Manual control
description: How Adaptive Lighting detects and respects manual changes.
---

When you (or another automation) change a light's brightness or color directly, Adaptive Lighting Redux notices and **pauses adaptation per attribute** by default. You don't have to fight the integration — it gets out of the way as soon as you take over.

## How detection works

Every `light.turn_on` and `light.toggle` service call carries a Home Assistant **context ID**. Adaptive Lighting tracks its own service calls so they don't count as manual adjustments.

For each manual call the integration records:

- Whether **brightness** was set or stepped in the call → flags `brightness_manual = true`.
- Whether **any color attribute** was set (`color_temp_kelvin`, `rgb_color`, `xy_color`, …) → flags `color_manual = true`.

These flags live on the controller's per-light state and are exposed via the [adaptation status sensor](../../reference/sensors-switches/) as `brightness_manual` and `color_manual`.

When Adaptive Lighting adds adaptive values to a turn-on call, it uses the caller's explicit brightness and color settings to decide what is manual. An initial report from that same light and call may still show the previous temperature while the light settles; that report doesn't start a new manual override.

When a brightness or color adjustment targets several lights or a light group, Home Assistant can apply it in one call. If the attached lights are already on, need no adaptive change, and no [device workaround](../light-control-mode/) needs to change the command, Adaptive Lighting passes the adjustment through without resending unchanged values. This works the same from a dashboard, remote, or automation. Any attribute that isn't under manual control can still adapt on the next interval.

## Adapt modes

The behavior after detection depends on the [adapt mode](../controllers/#general). The controller default is `adapt_partial`; per-light overrides can change it.

| Mode | Behavior |
|---|---|
| `adapt_all` | **Always adapt.** Manual changes are overwritten on the very next push (turn-on or interval tick). Useful when the user must never override a critical area. |
| `adapt_partial` | **Default.** Pauses only the attribute(s) you actually set. If you only changed brightness, color temperature continues to adapt. If you changed both, both pause. |
| `adapt_none` | **Pause everything** for that light. The adaptation stops sending updates entirely until manual control is reset. |

## How manual flags are reset

| Trigger | Result |
|---|---|
| Light turns **off** | All manual flags cleared automatically. Turning the light back on starts fresh. |
| `set_manual_control` service with `manual_control: false` | Flags cleared without toggling the light ([Services](../../reference/services/)). |
| New AL-issued `turn_on` (interval tick or sleep-mode toggle) | Does **not** clear manual flags — that is the whole point of detection. |

## Status sensor states under manual control

The [`sensor.alx_<light>` adaptation sensor](../../reference/sensors-switches/) reports:

- `adapting_all` — neither attribute is manual (or the light has no capabilities to track).
- `adapting_brightness` — brightness adapts; color is paused (manual).
- `adapting_color` — color adapts; brightness is paused (manual).
- `paused` — every adaptable attribute is manual, or `adapt_mode = adapt_none`.

Combined with `idle` (light off), `disabled`/`unsupported`, and `suspended` (solar geometry unavailable), the sensor gives a complete view of why a particular bulb is or isn't being adjusted.

## Worked example

Setup: bedroom controller with default `adapt_partial`. Bulb A is on, currently adapted.

1. You drag the brightness slider down to 30 % for an evening reading session.
2. Adaptive Lighting receives the manual `light.turn_on`. `brightness_manual` becomes `true`. `color_manual` stays `false`.
3. The next interval tick pushes a new color temperature to the bulb (color still adapting), keeps brightness at the value you set.
4. Half an hour later, you change to a warmer scene. `color_manual` becomes `true` too. The status sensor now reads **paused**.
5. You turn the light off. Both flags reset.
6. You turn it back on with the wall switch. The interceptor sees the call has no `brightness=` or color attributes — it injects fully adaptive values, the light comes up at whatever the curve says for *now*.

## Forcing manual control via service

Use `adaptive_lighting_redux.set_manual_control` to flag a light as manually controlled even if no service call set its values, or to clear flags without toggling the bulb:

```yaml
service: adaptive_lighting_redux.set_manual_control
data:
  entity_id: light.bedroom_a
  manual_control: true
```

You can target specific lights, an entire controller, or both:

```yaml
service: adaptive_lighting_redux.set_manual_control
data:
  controller_id: 01HXXXXXXXXXXXXXXXX  # config-entry id of the controller
  manual_control: false                # release everything attached to it
```

See [Services reference](../../reference/services/) for the full schema.

## Limitations

- Detection requires HA to actually observe the change. If you press a wall switch that doesn't report state back (some legacy Zigbee devices), Adaptive Lighting cannot tell.
- A manual call that sets only `transition` without brightness or color is **not** treated as manual.
- Calls fired with the same context as Adaptive Lighting's own service calls (extremely unlikely outside test rigs) would be invisible to detection.
