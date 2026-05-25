---
title: Sleep mode
description: Per-light sleep flag, the controller switch, and how it interacts with adaptation.
---

Sleep mode forces lights to a dedicated **sleep brightness** and **sleep color temperature**, overriding the normal sun curve. Use it for late-night minimal lighting, baby rooms, or any scenario where you want to bypass the daytime adaptation entirely.

## Defaults

| Setting | Default | Where to change |
|---|---|---|
| Sleep color temperature | `1000 K` (very warm amber) | Controller → **Sleep mode** section |
| Sleep brightness | `1 %` | Controller → **Sleep mode** section |
| Auto sleep mode | `false` | Controller → **Sleep mode** section |
| Sleep-mode toggle transition | `10 s` | Controller → **Updates** section |

## Toggle entity

Each controller exposes one switch:

```
switch.alx_<controller>_sleep_mode
```

- **Turn on** → sleep mode is enabled for **every light attached** to this controller.
- **Turn off** → sleep mode is disabled for every light attached to this controller, and lights resume normal adaptation.

The toggle uses the **sleep-mode toggle transition** (default 10 s) so the visual change feels responsive. Subsequent periodic refreshes use the regular [transition](../controllers/#updates).

The switch's `is_on` reflects whether **any** managed light is in sleep mode (it's a logical OR).

## Automatic sleep mode

You can automate sleep mode transitions in two ways:

1. **Auto sleep mode (persistent):** Enable this in the controller options under the **Sleep mode** section. The integration will then automatically engage sleep mode at the configured sleep time and disengage it at the configured wake time every day.
2. **`set_schedule` service (temporary):** Call the [`set_schedule`](../../reference/services/) service with `auto_sleep_mode: true`. This acts as a one-shot override that persists across Home Assistant restarts and auto-clears at the next morning boundary.

## Per-light sleep flag

Sleep is tracked **per-light**, not just on the controller. The switch above is a convenience that toggles every member at once, but you can flip individual lights via the [`set_manual_control`](../../reference/services/) service combined with custom automations, or via diagnostics-only reads.

The [`sensor.alx_<light>`](../../reference/sensors-switches/) carries a `sleep_mode` attribute reflecting that per-light flag.

## How sleep mode appears in the status sensor

The adaptation status sensor (`sensor.alx_<light>`) does **not** have a dedicated `sleeping` state. When sleep mode is active, the sensor still reports `adapting_all` (or `adapting_brightness` / `adapting_color`), because the adaptation engine is still in control of the light — it has just swapped its targets from the daytime sun curve to the configured sleep values.

The opposite of `adapting_*` is `paused`, which means you have taken manual control. Sleep mode and `paused` are independent: a fully manually-controlled light stays `paused` even when its `sleep_mode` attribute is `true`.

To detect sleep mode programmatically, read the sensor's `sleep_mode` attribute (`true` / `false`), or look for a `sleep_mode` entry in the `adjustments` attribute (which also exposes the brightness and CT values that were applied).

## Interaction with manual control

Sleep mode and manual control are independent layers:

| Sleep mode | Manual flag | Light's actual values |
|---|---|---|
| Off | None | Adaptive curve (sun-driven) |
| Off | Brightness manual | Color from curve, brightness as you set it |
| Off | Both manual | Whatever you set, no adaptation |
| **On** | None | Sleep brightness + sleep color temperature |
| **On** | Brightness manual | Sleep color temperature only; brightness frozen at your manual value |
| **On** | Both manual | Whatever you set; sleep mode does not override manual settings |

`adapt_partial` (default) is what makes the middle rows possible. With `adapt_all`, the manual columns collapse — sleep mode wins outright on the next tick.

## Common patterns

### Wake-up routine

Use a Home Assistant automation: turn the sleep-mode switch off at, say, 06:30. Lights will fade from sleep values to the curve values over the configured **sleep-mode toggle transition** (10 s by default).

```yaml
automation:
  - alias: Disable bedroom sleep mode in the morning
    triggers:
      - trigger: time
        at: "06:30:00"
    actions:
      - action: switch.turn_off
        target:
          entity_id: switch.alx_bedroom_sleep_mode
```

### Bedtime button

Bind a wall remote or button helper to turn the sleep-mode switch on. Adaptive Lighting will immediately fade all attached lights to the dim warm sleep values without affecting the rest of the house.

### Per-room sleep

Sleep mode is scoped per controller. Run one controller per bedroom and you can put each occupant to sleep independently via their own `switch.alx_<bedroom>_sleep_mode`.

## Limitations

- Sleep mode only changes brightness and color temperature. It does not turn lights on or off — that is up to your automations.
- Lights that don't support brightness or color temperature (on/off-only bulbs) are skipped entirely, just like for normal adaptation.
- Sleep mode's `sleep_color_temp` is still clamped to each bulb's `min_color_temp_kelvin`/`max_color_temp_kelvin`. If a bulb cannot reach 1000 K, it goes as warm as it can.
