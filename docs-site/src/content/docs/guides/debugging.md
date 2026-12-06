---
title: Debugging
description: Logs, diagnostics dumps, and common issues.
---

When adaptation does not behave the way you expect, work through these tools in order.

## 1. Check the status sensor

`sensor.alx_<light>` tells you immediately what state the integration thinks the light is in. See [Sensors & switches](/ha-adaptive-lighting-redux/reference/sensors-switches/) for what each state means.

The most common cases:

- **`disabled`** — the controller switch or per-light switch is off.
- **`paused`** — manual control was detected. Turn the light off and on again, or call `set_manual_control` with `false`.
- **`suspended`** — solar geometry is unavailable, so the controller has paused adaptation until location or solar-event data is available again.
- **`unsupported`** — the light is on/off only. The integration cannot adapt brightness or color temperature.
- **`idle`** — the light is currently off; nothing to do.

## 2. Enable debug logging

Add to `configuration.yaml`:

```yaml
logger:
  default: warning
  logs:
    custom_components.adaptive_lighting_redux: debug
```

Restart Home Assistant. The log will show every interceptor decision, every periodic refresh, and every dispatcher event. Look for:

- Lines from `interceptor` — these tell you whether your `light.turn_on` call was modified, and which adaptive values were injected.
- Lines from `controller` and `controller.tick` — these show the periodic refresh.
- Lines from `manual_control` — these show what attributes were marked manual and why.

## 3. Download a diagnostics dump

**Settings → Devices & Services → Adaptive Lighting Redux → ⋮ → Download diagnostics**.

The dump is JSON and includes:

- Controller `data`, `options`, and every subentry (with the per-light overrides).
- The current sun elevation in degrees.
- The five primary solar events used today (`dawn`, `sunrise`, `noon`, `sunset`, `dusk`) plus visible sunrise/sunset.
- A `today_sun_events` list with **all 18** solar event anchors for today, both in UTC and local time, with availability and reason for any unavailable events.
- A `horizon_profile` block with the cached PVGIS samples (`azimuths_deg`, `heights_deg`) plus visible-event errors if any.
- For each managed light: on/off state, sleep flag, configured + resolved control mode, current adaptive brightness/CT, manual flags, and detected capabilities.

This is the single most useful artifact for diagnosing "why did the light go to value X at time Y?".

Diagnostics omit exact coordinates and raw PVGIS request errors. They still contain entity names, solar event times, and terrain samples, so review the dump before sharing it publicly.

## Common issues

### "My new IKEA Tradfri bulb flickers on turn-on"

Switch the [light's control mode](/ha-adaptive-lighting-redux/guides/light-customization/#control-mode) to `tradfri` (Zigbee2MQTT users: `tradfri_z2m`). The `auto` mode tries to detect this from manufacturer/model strings. On `tradfri_z2m`, the `execute_if_off` optimization is automatically skipped for models (`LED1733G7`, `LED1835C6`, `LED1545G12`, `LED1537R6`, `LED1739R5`) that are known to not support setting color while off.

### "Brightness or color does not change throughout the day"

Check, in order:

1. The status sensor. Anything other than `adapting_all` / `adapting_brightness` / `adapting_color` means adaptation is intentionally not running. If it reads `suspended`, check Home Assistant's location settings and the diagnostics solar-event section.
2. The controller's [adapt mode](/ha-adaptive-lighting-redux/guides/controllers/#adaptation-mode). `adapt_partial` is the default and respects manual flags; `adapt_none` pauses all adaptation for that light until manual control is reset.
3. The diagnostics dump. Compare `adaptive_brightness_pct` and `adaptive_color_temp_kelvin` for the affected light against what you expect at the current sun elevation.

### "Lights jump back to adaptive values after I dim them with the wall switch / app"

This is the manual-control system at work. By default, manually changing brightness pauses **only brightness**; color continues to adapt. To stop the light from being touched at all, call `set_manual_control` with `manual_control: true`, or turn the per-light switch off.

See the [manual control guide](/ha-adaptive-lighting-redux/guides/manual-control/) for how detection works.

### "Visible sunrise / visible sunset is missing or wrong"

The integration fetches a horizon profile when a controller needs a visible sunrise or sunset anchor, then caches it under `<config>/.storage/adaptive_lighting_redux/`. Diagnostics read that cache without making a network request. Look at `horizon_profile` in the diagnostics dump:

- `available: false` — no readable profile is cached for the current location. This is expected when no controller uses a visible anchor.
- `available: true` but `visible_events_error` is set — the sun never rises above your local horizon at this date/latitude (e.g. polar winter). The integration falls back to standard sunrise/sunset.

See the [solar events guide](/ha-adaptive-lighting-redux/guides/solar-events/) for the full fallback chain.

### "Two controllers fight over the same light"

A light can only belong to one controller. The Add-light flow blocks attaching a light that is already attached. If you got into this state by manually editing storage files, remove one of the subentries.

### "It still does not work"

Open an issue at <https://github.com/protyposis/ha-adaptive-lighting-redux/issues> with:

- The diagnostics dump, after reviewing it for information you don't want to share.
- Debug-level logs covering one full reproduction of the problem.
- A description of expected vs. actual behavior.
