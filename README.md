# Adaptive Lighting Redux

Adaptive Lighting Redux is a Home Assistant custom integration that automatically adjusts the brightness and color temperature of your lights throughout the day. It mimics the natural cycle of the sun to provide cool, bright light during the day and warm, dim light at night, helping to maintain your circadian rhythm.

## Features

- Automatic adjustment of light color temperature (Kelvin) and brightness (percentage).
- Multiple controllers allowing different settings for different areas of your home.
- Flexible brightness curves (Natural, Linear, Tanh). See [Brightness Curves](#brightness-curves) for shape details.
- Manual control detection to prevent the integration from fighting against your manual adjustments.
- Sleep mode for ultra-low brightness and extra-warm colors during the night.
- Device-specific control modes for common hardware quirks (IKEA Tradfri).

## Installation

### HACS (Recommended)

1. Open HACS in your Home Assistant instance.
2. Go to Integrations.
3. Click the three dots in the top right corner and select Custom repositories.
4. Add `https://github.com/home-assistant-community/adaptive-lighting-redux` with the category `Integration`.
5. Search for "Adaptive Lighting Redux" and click Download.
6. Restart Home Assistant.

### Manual

1. Download the `adaptive_lighting_redux` folder from the `custom_components` directory in this repository.
2. Copy the folder into your Home Assistant's `custom_components` directory.
3. Restart Home Assistant.

## Removal

1. Go to Settings → Devices & Services.
2. Find **Adaptive Lighting Redux** and click it.
3. Remove each attached light by clicking the three dots next to the light subentry and selecting Delete.
4. Click the three dots next to the integration entry and select Delete.
5. Restart Home Assistant.

If you installed via HACS, also uninstall the integration from HACS after removing it from HA.

## Configuration

Adaptive Lighting Redux uses a two-level configuration architecture.

### 1. Controller Level

A controller defines the global behavior for a group of lights. You create a controller via the Home Assistant UI (Settings -> Devices & Services -> Add Integration -> Adaptive Lighting Redux).

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| Controller name | string | | Unique name for this controller. |
| Warmest color temperature | int | 2700 | Color temperature in Kelvin used at night. |
| Coolest color temperature | int | 6500 | Color temperature in Kelvin used at solar noon. |
| Minimum brightness | int | 1 | Minimum brightness percentage (1-100). |
| Maximum brightness | int | 100 | Maximum brightness percentage (1-100). |
| Brightness curve | enum | natural | Shape of the curve: `natural`, `linear`, or `tanh`. |
| Sunrise offset | int | 0 | Minutes to shift the calculated sunrise. |
| Sunset offset | int | 0 | Minutes to shift the calculated sunset. |
| Fixed sunrise time | string | None | Optional fixed time (HH:MM:SS) to override sun calculation. |
| Fixed sunset time | string | None | Optional fixed time (HH:MM:SS) to override sun calculation. |
| Sleep color temperature | int | 1000 | Kelvin used when Sleep Mode is active. |
| Sleep brightness | int | 1 | Brightness percentage used when Sleep Mode is active. |
| Transition time | int | 45 | Duration in seconds for light changes. |
| Sleep-mode toggle transition | int | 10 | Duration in seconds applied when Sleep Mode is toggled on or off. Kept short so the toggle feels responsive. |
| Update interval | int | 90 | Seconds between automatic updates. |
| Manual control detection | enum | adapt_partial | How to handle manual changes (see below). |

### 2. Light Level (Subentries)

After creating a controller, you can attach individual lights to it. Each light can have its own specific control mode or overrides that take precedence over controller settings.

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| Control mode | enum | auto | How commands are sent to this light. See [Control Modes](#control-modes). |
| Override warmest temp | int | None | Use a specific warmest Kelvin for this light. |
| Override coolest temp | int | None | Use a specific coolest Kelvin for this light. |
| Override min brightness | int | None | Use a specific minimum brightness for this light. |
| Override max brightness | int | None | Use a specific maximum brightness for this light. |
| Override manual control | enum | None | Specific detection mode for this light. |

HA light groups are supported too. Turning on a group adapts each member light using the controller that owns that member, so cross-controller groups work as expected. Turning on a single member light still behaves normally. Group entities themselves cannot be attached as managed lights; the config flow rejects them.

## Brightness Curves

The `brightness_mode` setting selects how brightness varies between `min_brightness` and `max_brightness` as the sun moves between night and solar noon. `max_brightness` is the upper *endpoint* of the curve, not a proportional cap — different curves reach (or approach) it at different sun positions.

- **natural**: Holds `max_brightness` flat throughout the day; only ramps down toward `min_brightness` at night. Pick this if you want the lights at full configured brightness whenever the sun is up.
- **linear**: Linearly interpolates between `min_brightness` and `max_brightness` across the full sun cycle. Output is `(min + max) / 2` at sunrise/sunset and reaches `max` at solar noon.
- **tanh**: Smooth S-curve centered on the midpoint of `[min, max]`. Output is `(min + max) / 2` at sunrise/sunset and only *approaches* `max_brightness` near solar noon — it never holds at the endpoint for long.

If two controllers with different curves seem to disagree at the same moment, that is the curve shape, not a bug: e.g. with `natural` (max 100) and `tanh` (max 80), midday you may see 100% on one and ~70% on the other; near dawn/dusk you may see ~98% vs ~38%.

## Manual Control Modes

The `adapt_mode` setting determines how Adaptive Lighting Redux behaves when it detects that a light has been manually adjusted (either through the UI, a physical switch, or another automation).

- **adapt_all**: Always apply adaptive settings. Any manual change will be overwritten by the next update interval.
- **adapt_partial**: Only adapt attributes that haven't been manually set. If you manually change the brightness, the color temperature will still adapt, but the brightness will remain at your manual setting.
- **adapt_none**: Stop all adaptive updates for the light until manual control is reset.

## Sleep Mode

Sleep mode is a special state that can be activated for a controller. When active, it forces the lights to the `sleep_color_temp` and `sleep_brightness` values. This is typically used for nighttime or when you need minimal, non-disruptive lighting.

## Services

### adaptive_lighting_redux.apply
Apply current adaptive settings to one or more lights immediately.

```yaml
service: adaptive_lighting_redux.apply
data:
  entity_id: light.living_room
```

### adaptive_lighting_redux.set_manual_control
Enable or disable manual control for specific lights.

```yaml
service: adaptive_lighting_redux.set_manual_control
data:
  entity_id: light.living_room
  manual_control: true
```

## Control Modes

The Control mode setting on each attached light selects how Adaptive Lighting Redux talks to that light's firmware. This is unrelated to the Zigbee gateway you use (Z2M, ZHA, deCONZ, …) — it addresses limitations inside the light's own firmware.

- **Auto-detect (recommended)**: Auto-detect selects the best mode for a light based on the light's manufacturer, model, and integration.
- **Default**: Default behavior suitable for most lights.
- **IKEA Tradfri**: IKEA Tradfri lights cannot transition brightness and color in parallel due to limitations in their firmware, and they ignore commands during color transitions. This mode does not use transitions and works with all Zigbee bridges. Pair with a short update interval (30 seconds) so changes still look gradual.
- **IKEA Tradfri for Zigbee2MQTT 2.4.0+**: IKEA Tradfri lights cannot transition brightness and color in parallel due to limitations in their firmware, and they ignore commands during color transitions. This mode splits updates into two sequential commands so both transition smoothly, and relies on a workaround in Zigbee2MQTT to prevent ignored commands.

## FAQ / Troubleshooting

### My lights are flickering or changing abruptly.
Check your `update_interval` and `transition_time`. If the interval is shorter than the transition, commands may overlap. Try increasing the interval or decreasing the transition.

### Manual control is not being detected.
Ensure your lights support reporting their state back to Home Assistant. If the state doesn't update in HA when you use a physical switch, Adaptive Lighting cannot detect the change.

### How do I reset manual control?
You can use the `adaptive_lighting_redux.set_manual_control` service with `manual_control: false`, or simply toggle the light off and on.

## How Data Is Updated

Adaptive Lighting Redux uses a push-based update model. When a light turns on, adaptive values (brightness and color temperature) are injected directly into the `light.turn_on` call before it reaches the light — there is no visible two-step where the light first turns on at a default value and then adjusts.

Periodic updates run on the configured **Update interval** (default 90 seconds). On each tick, the integration recalculates the current sun position and pushes new values to all lights that are on and not under manual control.

## Use Cases

- Maintaining a natural circadian rhythm by automatically shifting light color and brightness throughout the day.
- Creating a gentle, warm night-light environment with sleep mode during late evening or overnight hours.
- Managing multiple rooms independently with separate controllers, each with their own color temperature and brightness ranges.
- Combining automated adaptation with manual overrides so that manual adjustments are respected without disabling the whole integration.

## Supported Lights

Any Home Assistant light entity that reports `supported_color_modes` is supported. This includes lights with:

- Brightness-only control (`brightness` color mode)
- Color temperature control (`color_temp` color mode)
- Both brightness and color temperature

Lights that support only on/off (no brightness or color temperature) are detected automatically and skipped — the integration will not attempt to send unsupported attributes to them.

Light groups cannot be attached directly. The config flow expands a group to its individual members and attaches each one separately, so per-light adaptation works correctly.

## Supported Functions

| Function | Description |
|---|---|
| Brightness adaptation | Automatically adjusts brightness based on sun position |
| Color temperature adaptation | Automatically adjusts color temperature (Kelvin) based on sun position |
| Sleep mode | Forces minimum brightness and warmest color, overriding the sun curve |
| Manual control detection | Pauses adaptation per-attribute when a manual change is detected |
| Per-light overrides | Each light can override the controller's temperature and brightness ranges |
| Per-light control mode | Selects the correct command sequence for lights with firmware quirks |
| Force-apply service | Immediately pushes current adaptive values to one or more lights |
| Manual control service | Locks or unlocks adaptation for specific lights via service call |

## Known Limitations

- **On/off-only lights**: Lights that support only on/off and do not report brightness or color temperature are not adapted. The adaptation status sensor will show "Not supported" for these lights.
- **Firmware quirks**: Some lights (notably IKEA Tradfri) have firmware limitations that prevent simultaneous brightness and color transitions. Use the matching Control mode to work around this.
- **Group entities**: Light group entities cannot be attached as managed lights. Add the individual member lights instead.
