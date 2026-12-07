# Adaptive Lighting Redux

<img src="custom_components/adaptive_lighting_redux/brand/icon.png" alt="Adaptive Lighting Redux logo" width="128">

[![Home Assistant 2026.11+](https://img.shields.io/badge/HA-2026.11%2B-blue.svg)](https://www.home-assistant.io)

Adaptive Lighting Redux (ALX) does what [Adaptive Lighting](https://github.com/basnijholt/adaptive-lighting) does: it adjusts your lights’ brightness and color temperature throughout the day, so they’re cool and bright by day and warm and dim at night. Ideally, you won’t notice much difference in how your lights behave day to day. ALX is a fresh implementation with an architecture that makes it easier to test, maintain, and extend, whether you’re working on it yourself or with a coding agent.

> **Full documentation:** [Adaptive Lighting Redux documentation](https://protyposis.github.io/ha-adaptive-lighting-redux/)

## What you get

- **An easy start.** Create a controller, attach a light, and start with sensible defaults. When new lights appear in Home Assistant, ALX can suggest attaching them to a controller.
- **Configuration designed around the Home Assistant UI.** Setup is as simple as Home Assistant allows, and you can tune everything from the UI. Give different rooms their own settings or override them for individual lights when you need to.
- **A lighting rhythm built around dawn and dusk.** Lights brighten and cool gradually in the morning, hold steady through the day, then dim and warm gradually in the evening. Pick from 18 solar anchors, from astronomical twilight to the moment the sun clears your local horizon. You can also align the brightness ramps with your wake and sleep times while keeping color temperature on the solar schedule.
- **A daily cycle anywhere in the world.** Even when the sun never rises or sets, ALX uses configurable daylight limits to give your lights a daily rhythm through polar night and midnight sun.
- **Adaptive settings from turn-on.** ALX applies the current brightness and color temperature as part of Home Assistant’s turn-on command, then keeps them in step with the daily cycle while the light is on.
- **Manual control that respects what you changed.** Adjust brightness without pausing color adaptation, or change the color without freezing brightness.
- **A dedicated sleep mode.** Use a switch to apply your preferred nighttime brightness and color temperature.
- **Light groups that work across rooms.** Turn on a group and each light adapts according to its own controller. Optional room-based color-temperature normalization helps lights with different capabilities look more consistent together.
- **Built-in fixes for device quirks.** ALX recognizes lights with known firmware quirks, such as IKEA Tradfri and Kajplats bulbs, and automatically applies the right workaround to those lights only.
- **Tools to find and fix problems.** Per-light status sensors show what’s being adapted, while debug logs and downloadable diagnostics help explain why a light isn’t behaving as expected.

<!-- ha-marketplace:exclude-start -->
## Why I built ALX

I’m a huge fan of the original Adaptive Lighting and have contributed to it on several occasions. Unfortunately the project grew beyond the simple design it started with, and I repeatedly spent more time tracing interactions and fixing unintended side effects than making the improvement I wanted to make. After several attempts to refactor parts of it, I decided a fresh start was worth trying. ALX is that fresh start: keep the everyday lighting experience familiar and make the code easier to understand and change.

- **Clear boundaries make changes easier to implement and test.** Lighting calculations are separate from Home Assistant’s event handling and device control. That lets us test the calculations in isolation and verify how the pieces work together in Home Assistant.
- **Event driven.** ALX reacts to turn-on commands and state changes as they happen, without waiting for a polling cycle. Periodic updates keep the lighting curve moving without polling lights for their state, keeping background work and resource use low.
- **Platinum quality.** The project’s audit found that ALX meets the applicable rules through Platinum on the [Home Assistant Integration Quality Scale](https://contributors.home-assistant.io/core/quality-scale/rules/). CI runs strict type checks on the integration and enforces more than 95% line coverage in every integration module.
- **A modern baseline.** ALX starts with Home Assistant 2026.11 and uses its APIs directly, without compatibility shims for older releases.

## Installation

[![Open Adaptive Lighting Redux in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=protyposis&repository=ha-adaptive-lighting-redux&category=integration)

1. Open the Marketplace link above as a Home Assistant administrator. If prompted, connect GitHub and confirm adding the repository.
2. Select **Install** and confirm the version.
3. If Home Assistant prompts you to restart, follow the repair under **Settings → System → Repairs** before starting setup.

If the button doesn't open your instance, go to **Settings → Marketplace → Add from link** and enter `https://github.com/protyposis/ha-adaptive-lighting-redux`. Choose **Integration** if asked for the type.

See the [installation guide](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/installation/) for installation and updates.
<!-- ha-marketplace:exclude-end -->

## First setup

If the Marketplace didn't open setup after installation, use this button or go to **Settings → Devices & services → Add integration**.

[![Start Adaptive Lighting Redux setup in Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=adaptive_lighting_redux)

1. Create a controller, using the defaults if you're getting started.
2. Select **Add light** on the controller's device page to attach a light.
3. Turn on the attached light in Home Assistant and check its adaptation status.

See the [First setup guide](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/setup/) for the full walkthrough.

## Requirements

- Home Assistant ≥ 2026.11.0
- At least one light already in Home Assistant that supports dimming or adjustable color.
- No extra Python packages to install.

## Releases

Release PRs are prepared on the **first and third Monday of each month (UTC)** when there are new features or fixes to ship. A release is published after a maintainer merges the PR and CI passes. Urgent fixes may be released sooner.

## Documentation map

| Page | What it covers |
|---|---|
| [Installation](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/installation/) | Marketplace installation and updates |
| [Setup](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/setup/) | Controller and light walkthrough |
| [Controllers](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/controllers/) | Every controller-level option |
| [Light customization](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/light-customization/) | Per-light overrides and control modes |
| [Light groups](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/light-groups/) | Auto-split behavior and cross-controller groups |
| [Solar events](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/solar-events/) | All 18 anchors, fallback chains, horizon |
| [Brightness curve](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/visualizations/) | Curve shape and worked examples |
| [Manual control](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/manual-control/) | How overrides are detected and reset |
| [Sleep mode](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/sleep-mode/) | Per-light sleep flag and the controller switch |
| [Actions](https://protyposis.github.io/ha-adaptive-lighting-redux/reference/services/) | Manual control and schedule overrides |
| [Sensors & switches](https://protyposis.github.io/ha-adaptive-lighting-redux/reference/sensors-switches/) | Adaptation status sensor and toggles |
| [Debugging](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/debugging/) | Logs, diagnostics, common issues |
| [Comparison](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/comparison/) | Side-by-side comparison with the original Adaptive Lighting integration |
| [Migration](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/migration/) | Coming from the original Adaptive Lighting integration |
| [Removal](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/removal/) | Clean uninstall |
| [Privacy](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/privacy/) | Data handling and external requests |

## Actions

`adaptive_lighting_redux.set_manual_control` — Mark lights as manually controlled (pausing adaptation) or return them to automatic control. Specify `entity_id`, `controller_id`, or both:

```yaml
action: adaptive_lighting_redux.set_manual_control
data:
  entity_id: light.living_room
  manual_control: true
```

## Entities created

Per controller:
- `switch.alx_<controller>` — master enable/disable.
- `switch.alx_<controller>_sleep_mode` — sleep mode toggle.

Per attached light:
- `switch.alx_<light>` — per-light enable/disable.
- `sensor.alx_<light>` — adaptation state (`adapting_all`, `adapting_brightness`, `adapting_color`, `paused`, `idle`, `disabled`, `suspended`, `unsupported`).

## Architecture (TL;DR)

Layered: pure Python modules (`adaptation_engine`, `sun_tracker`, `manual_control`, `area_resolver`, `event_resolver`) with no HA dependency, plus thin HA adapters (`controller`, `light_adapter`, `interceptor`, `sensor`, `switch`). Adaptive values are injected by intercepting `light.turn_on`/`light.toggle` service calls; periodic refresh handles already-on lights at the configured interval. See `AGENTS.md` for the full architecture reference.

## Contributing

[Report a problem](https://github.com/protyposis/ha-adaptive-lighting-redux/issues) or [open a pull request](https://github.com/protyposis/ha-adaptive-lighting-redux/pulls).
