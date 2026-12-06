---
title: First setup
description: Walk through creating a controller and adding lights.
---

After [installing](../installation/) the integration and restarting Home Assistant, you can create your first controller. Adaptive Lighting Redux uses a **two-level configuration**:

1. A **controller** holds the global settings (color-temperature range, brightness range, curve, anchors, sleep values, intervals, manual-control mode).
2. Each light you want adapted is attached to a controller as a **subentry**, optionally with per-light overrides.

## Create a controller

1. Go to **Settings → Devices & Services**.
2. Click **Add Integration** (bottom right) and search for **Adaptive Lighting Redux**.
3. Give the controller a descriptive **name** (e.g. *Living room*, *Bedrooms*) — this becomes part of the controller's switch and sleep-mode entity IDs.
4. Accept the defaults for now or adjust the [controller options](../controllers/) you care about. You can change everything later via **Configure**.
5. Click **Submit**.

You will see a new device with three entities:

| Entity | Purpose |
|---|---|
| `switch.alx_<controller>` | Master toggle for the whole controller |
| `switch.alx_<controller>_sleep_mode` | Sleep mode toggle ([Sleep mode](../sleep-mode/)) |
| Diagnostic config entries | Live values exposed via diagnostics ([Debugging](../debugging/)) |

The controller starts running immediately at the configured **Update interval** (default 90 s).

## Add lights

When Home Assistant registers a new enabled light, Adaptive Lighting Redux offers it under
**Settings → Devices & Services → Discovered**, provided you have an enabled controller
created through the UI. Select **Add**, choose a controller, and confirm. The light uses the
controller's defaults. Select **Ignore** if you don't want the suggestion.
Pending suggestions disappear if you remove or disable the last eligible controller.

Use the steps below for existing lights, lights that don't appear in discovery, or light groups:

1. Open the controller's device page (**Settings → Devices & Services → Adaptive Lighting Redux → \<your controller\>**).
2. Click **Add light** (subentries section).
3. Pick a single light entity, **or pick a light group** — groups are [auto-expanded into one subentry per member](../light-groups/).
4. Optionally set per-light overrides ([Light customization](../light-customization/)).
5. Submit.

Each attached light gets two helper entities:

| Entity | Purpose |
|---|---|
| `switch.alx_<light>` | Per-light enable/disable for adaptation |
| `sensor.alx_<light>` | Adaptation state (`adapting_all`, `adapting_brightness`, `paused`, `idle`, `disabled`, `suspended`, `unsupported`) |

## How adaptation actually starts

Adaptation does **not** wait for the next update tick:

- When a light **turns on**, the integration intercepts the `light.turn_on`/`light.toggle` service call and injects the correct brightness and color temperature **into the same call**. The light comes up at adaptive values immediately — no visible two-step.
- While a light is **already on**, the controller pushes new values on every tick (default every 90 seconds), respecting [manual-control](../manual-control/) flags.

If you change controller options (curves, ranges, intervals…), the change takes effect immediately for already-on lights — no restart needed.

## Next steps

- Tune [controller options](../controllers/) for your latitude and routine (including optional [daily cycle](../controllers/#daily-cycle) overrides).
- Pick the right [solar anchors](../solar-events/) (e.g. switch to *visible sunrise* if you live in a valley or behind a mountain).
- See the [brightness curve](../visualizations/) page for worked scenarios at different latitudes and seasons.
- Set up [sleep mode](../sleep-mode/) for the night.
