---
title: First setup
description: Walk through creating a controller and adding lights.
---

After [installing](../installation/) the integration and restarting if prompted, you can create your first controller. Adaptive Lighting Redux uses a **two-level configuration**:

1. A **controller** holds the global settings (color-temperature range, brightness range, curve, anchors, sleep values, intervals, manual-control mode).
2. Each **attached light** uses the controller's settings, with optional per-light overrides.

## Create a controller

1. If setup didn't open after installation, go to **Settings → Devices & services → Add integration** and search for **Adaptive Lighting Redux**.
2. Give the controller a descriptive **name** (e.g. *Living room*, *Bedrooms*) — this becomes part of the controller's switch and sleep-mode entity IDs.
3. Accept the defaults for now or adjust the [controller options](../controllers/) you care about. You can change them later via **Configure**.
4. Click **Submit**.

The new controller device has two switches:

| Entity | Purpose |
|---|---|
| `switch.alx_<controller>` | Master toggle for the whole controller |
| `switch.alx_<controller>_sleep_mode` | Sleep mode toggle ([Sleep mode](../sleep-mode/)) |

Two optional [diagnostic sensors](../../reference/sensors-switches/) show the controller's current adaptive brightness and color-temperature targets.

The controller starts running immediately at the configured **Update interval** (default 90 s).

## Add lights

When Home Assistant registers a new enabled light that isn't already attached, Adaptive Lighting
Redux offers it under **Settings → Devices & Services → Discovered**, provided you have an enabled
controller created through the UI. Select **Add**, choose a controller, and confirm. The light
uses the controller's defaults. Select **Ignore** if you don't want the suggestion.
A pending suggestion disappears if you attach that light from any controller's device page.
Pending suggestions also disappear if you remove or disable the last eligible controller.

Use the steps below for existing lights, lights that don't appear in discovery, or light groups:

1. Open the controller's device page (**Settings → Devices & services → Adaptive Lighting Redux → \<your controller\>**).
2. Click **Add light**.
3. Pick a light entity or [a light group](../light-groups/) to attach its members individually.
4. Optionally set per-light overrides ([Light customization](../light-customization/)).
5. Submit.

Each attached light gets two helper entities:

| Entity | Purpose |
|---|---|
| `switch.alx_<light>` | Per-light enable/disable for adaptation |
| `sensor.alx_<light>` | [Adaptation status](../../reference/sensors-switches/), including whether brightness or color is being adapted |

Turn on an attached light in Home Assistant and check its adaptation status. If it stays unsupported, check the light's [reported capabilities](../light-customization/#capability-detection).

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
