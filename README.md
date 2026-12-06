# Adaptive Lighting Redux

<!-- ha-marketplace:exclude-start -->
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz)
<!-- ha-marketplace:exclude-end -->
[![Home Assistant 2026.11+](https://img.shields.io/badge/HA-2026.11%2B-blue.svg)](https://www.home-assistant.io)

Home Assistant custom integration that automatically adjusts the brightness and color temperature of your lights to follow the sun — cool and bright by day, warm and dim at night.

> **Full documentation:** **<https://protyposis.github.io/ha-adaptive-lighting-redux/>**

## Features

- Push-based adaptation injected at `light.turn_on` time — no visible two-step.
- Multiple controllers with independent settings and per-light overrides.
- 18 selectable solar anchors (civil/nautical/astronomical dawn-dusk, blue/golden hour, visible sunrise/sunset).
- Smooth circadian brightness and color-temperature curves anchored on the daily cycle.
- Per-attribute manual-control detection (brightness and color tracked separately).
- Sleep mode with dedicated brightness/temperature, exposed as a switch entity.
- Per-light control modes for IKEA Tradfri firmware quirks.
- Cross-controller light-group support (turning on a group adapts each member through its owning controller).
- Optional room-based color-temperature normalization.
- Diagnostics dump exposes today's full sun-event timeline and the local PVGIS horizon profile.

<!-- ha-marketplace:exclude-start -->
## Installation

### HACS (recommended)

[![Open HACS repository on My Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=protyposis&repository=ha-adaptive-lighting-redux&category=integration)
[![Add integration to My Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=adaptive_lighting_redux)

1. Click **Open HACS repository** to add this custom repository to HACS.
2. Search for **Adaptive Lighting Redux** in HACS and install it.
3. Restart Home Assistant.
4. Click **Add integration** to start setup.

### Manual

1. Copy `custom_components/adaptive_lighting_redux/` into your HA `custom_components/` directory.
2. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## First setup

1. **Settings → Devices & Services → Add Integration → Adaptive Lighting Redux** to create a controller.
2. Add lights to the controller via the **Add light** button on its device page.
3. Toggle the **Sleep mode** switch entity to override with the warmest/dimmest values.

See the [Setup guide](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/setup/) for the full walkthrough.

## Requirements

- Home Assistant ≥ 2026.11.0
- Python ≥ 3.14 (HA Core)
- No additional Python dependencies (uses `astral` and `voluptuous` already shipped with HA)

## Releases

A new stable release is published twice a month, on the **1st and 3rd Monday**, whenever there are new features or fixes to ship. Urgent fixes may be released sooner.

## Documentation map

| Page | What it covers |
|---|---|
| [Installation](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/installation/) | HACS and manual install paths |
| [Setup](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/setup/) | Controller and light walkthrough |
| [Controllers](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/controllers/) | Every controller-level option |
| [Light customization](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/light-customization/) | Per-light overrides and control modes |
| [Light groups](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/light-groups/) | Auto-split behavior and cross-controller groups |
| [Solar events](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/solar-events/) | All 18 anchors, fallback chains, horizon |
| [Brightness curve](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/visualizations/) | Curve shape and worked examples |
| [Manual control](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/manual-control/) | How overrides are detected and reset |
| [Sleep mode](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/sleep-mode/) | Per-light sleep flag and the controller switch |
| [Services](https://protyposis.github.io/ha-adaptive-lighting-redux/reference/services/) | `set_manual_control` reference |
| [Sensors & switches](https://protyposis.github.io/ha-adaptive-lighting-redux/reference/sensors-switches/) | Adaptation status sensor and toggles |
| [Debugging](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/debugging/) | Logs, diagnostics, common issues |
| [Comparison](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/comparison/) | Side-by-side comparison with the original Adaptive Lighting integration |
| [Migration](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/migration/) | Coming from the original Adaptive Lighting integration |
| [Removal](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/removal/) | Clean uninstall |
| [Privacy](https://protyposis.github.io/ha-adaptive-lighting-redux/guides/privacy/) | Data handling and external requests |

## Services

`adaptive_lighting_redux.set_manual_control` — Mark lights as manually controlled (pausing adaptation) or return them to automatic control. Specify `entity_id`, `controller_id`, or both:

```yaml
service: adaptive_lighting_redux.set_manual_control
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

Issues and pull requests welcome at <https://github.com/protyposis/ha-adaptive-lighting-redux>.
