# Adaptive Lighting Redux

[![Home Assistant 2026.11+](https://img.shields.io/badge/HA-2026.11%2B-blue.svg)](https://www.home-assistant.io)

Home Assistant custom integration that automatically adjusts the brightness and color temperature of your lights to follow the sun — cool and bright by day, warm and dim at night.

> **Full documentation:** [Adaptive Lighting Redux documentation](https://protyposis.github.io/ha-adaptive-lighting-redux/)

## Features

- Push-based adaptation applies brightness and color temperature at `light.turn_on` time.
- Multiple controllers with independent settings and per-light overrides.
- 18 selectable solar anchors (civil/nautical/astronomical dawn-dusk, blue/golden hour, visible sunrise/sunset).
- Smooth circadian brightness and color-temperature curves anchored on the daily cycle.
- Per-attribute manual-control detection (brightness and color tracked separately).
- Sleep mode with dedicated brightness/temperature, exposed as a switch entity.
- Per-light control modes for IKEA Tradfri firmware quirks.
- Cross-controller light-group support (turning on a group adapts each member through its owning controller).
- Optional room-based color-temperature normalization.
- Diagnostic tools, including per-light status sensors and debug logs, help you find and fix adaptation issues.

<!-- ha-marketplace:exclude-start -->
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

A new stable release is published twice a month, on the **1st and 3rd Monday**, whenever there are new features or fixes to ship. Urgent fixes may be released sooner.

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
