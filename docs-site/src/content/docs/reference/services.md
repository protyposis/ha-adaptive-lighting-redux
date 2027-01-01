---
title: Services
description: Service calls exposed by Adaptive Lighting Redux.
---

Adaptive Lighting Redux exposes the following actions. Most workflows do not need them — the per-light and per-controller switches and automatic manual-control detection cover normal use.

## `adaptive_lighting_redux.set_intensity`

Set [brightness intensity](../sensors-switches/#adaptive-lighting-intensity) for one or more attached lights. Use `entity_id` for light entities, light groups or main controller switches, and `area_id` for Home Assistant areas. You can combine both fields. Each light is updated once.

```yaml
action: adaptive_lighting_redux.set_intensity
data:
  area_id: living_room
  intensity: 50
```

This sets every attached light in the living room to 50% intensity, even across controllers. Each light keeps its own brightness limits and color schedule. Off lights stay off. The sliders retain their values after a restart.

```yaml
action: adaptive_lighting_redux.set_intensity
data:
  entity_id:
    - light.bedside
    - switch.alx_downstairs
  intensity: 100
```

Use `100` to restore the normal curve or `0` to hold each light at its minimum brightness. The action sets the current lights’ sliders. Lights added to an area or controller later keep their own values.

## `adaptive_lighting_redux.set_schedule`

Override today's wake and/or sleep time for the brightness ramp. Each field clears automatically when its time is reached. Pass `null` to revert to the configured default.

### Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `entity_id` | entity ID or list | **yes** | Select the controller switches to update. You can also pass a managed light ID to update its controller. |
| `wake_time` | time (HH:MM:SS) | no | Shift the morning brightness ramp to target this time. Pass `null` to clear. |
| `sleep_time` | time (HH:MM:SS) | no | Shift the evening brightness ramp to target this time. Pass `null` to clear. |
| `auto_sleep_mode` | boolean | no | When `true`, automatically switches to sleep mode at `sleep_time` and back at the shifted morning ramp start. Clears with the wake override. |
| `permanent` | boolean | no | When `true`, writes the provided values to the controller's persistent configuration instead of applying them as a temporary override. Changes will show up in the controller options UI. |

### Examples

Override tonight's sleep time and enable automatic sleep mode:

```yaml
service: adaptive_lighting_redux.set_schedule
data:
  entity_id: switch.living_room_adaptive_lighting
  sleep_time: "23:30:00"
  auto_sleep_mode: true
```

Clear a wake override:

```yaml
service: adaptive_lighting_redux.set_schedule
data:
  entity_id: switch.living_room_adaptive_lighting
  wake_time: null
```

Permanently update the controller's daily wake time:

```yaml
service: adaptive_lighting_redux.set_schedule
data:
  entity_id: switch.living_room_adaptive_lighting
  wake_time: "07:30:00"
  permanent: true
```

### Behavior

- **Persistence:** Schedule overrides (when `permanent` is `false`) persist across Home Assistant restarts. They are stored to disk and reloaded on startup, and still auto-clear at the next morning or evening boundary.
- **Auto-clearing:** The temporary `wake_time` and `auto_sleep_mode` clear together at the morning ramp start. The temporary `sleep_time` clears at the evening ramp start.
- **Auto sleep mode:** If `auto_sleep_mode` is enabled, the integration will toggle the controller's sleep mode switch for you at the overridden times.
- **Config priority:** These values override the `wake_time` and `sleep_time` set in the controller configuration for the current day only.

## `adaptive_lighting_redux.set_manual_control`

Mark lights as manually controlled (pausing adaptation) or return them to automatic control.

You must specify `entity_id`, `controller_id`, or both. When both are given, the targets are unioned.

Both actions ignore unsupported targets in a mixed selection and return an error if none of the targets can be updated.

### Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `entity_id` | list of `light.*` entity ids | no | Specific lights to change. |
| `controller_id` | list of controller config-entry ids | no | All lights attached to these controllers will be changed. |
| `manual_control` | boolean | **yes** | `true` pauses adaptation; `false` resumes it. |

### Examples

Pause one light:

```yaml
service: adaptive_lighting_redux.set_manual_control
data:
  entity_id: light.living_room
  manual_control: true
```

Resume every light on a controller:

```yaml
service: adaptive_lighting_redux.set_manual_control
data:
  controller_id: 01HZK4N9V8JBQ1S5W7XYZ0EXAMPLE
  manual_control: false
```

Combine both — the targets are unioned:

```yaml
service: adaptive_lighting_redux.set_manual_control
data:
  entity_id:
    - light.kitchen_ceiling
    - light.kitchen_counter
  controller_id: 01HZK4N9V8JBQ1S5W7XYZ0EXAMPLE
  manual_control: true
```

### Behavior

- Setting `manual_control: true` flags both brightness and color as manually overridden. The light keeps whatever state it currently has; the integration just stops touching it.
- Setting `manual_control: false` clears both flags and triggers an immediate refresh on lights that are currently on.
- Manual flags also reset automatically when a light turns off (off → on transitions are always considered automatic until the user changes a value).

See the [manual control guide](/ha-adaptive-lighting-redux/guides/manual-control/) for how this interacts with the interceptor and the per-attribute (brightness vs. color) tracking.

## `adaptive_lighting_redux.preview`

A preview runs normal Adaptive Lighting at the selected date and time. With the same settings and light state, each light gets the same brightness and color temperature it would get at that time during normal operation. Per-light overrides, sleep settings, manual control, and room and device limits still apply.

With an end time, the preview clock runs faster so you can watch the lighting change over the selected period. Lights you turn on during the preview use the current preview time. When the preview ends, the lights return to adapting to the current time. Home Assistant's clock and automations continue to run normally.

| Field | Default | Description |
|---|---|---|
| `entity_id` | — | Attached lights or light groups to preview. |
| `controller_id` | — | Preview every attached light on the selected controllers. Specify lights, controllers, or both. |
| `date` | today | Start date (`YYYY-MM-DD`). The lighting curve uses that date's solar events at your Home Assistant location. |
| `start_time` | `00:00:00` | Local time to hold or begin playback. |
| `end_time` | omitted | Omit to hold `start_time`. An end time at or before `start_time` falls on the next day. Use `00:00:00` for both times to play the full day. |
| `duration` | 30 s | Real elapsed seconds before normal adaptation resumes. Must be between 1 and 300 seconds. |

Hold the look of a summer evening at 7 p.m. for 30 seconds:

```yaml
action: adaptive_lighting_redux.preview
data:
  entity_id: light.living_room
  date: "2027-06-21"
  start_time: "19:00:00"
```

Play a full day in 30 seconds:

```yaml
action: adaptive_lighting_redux.preview
data:
  controller_id: 01HZK4N9V8JBQ1S5W7XYZ0EXAMPLE
  end_time: "00:00:00"
```

Times use Home Assistant's time zone. Playback crossing midnight uses the next day's lighting curve after midnight. On a daylight-saving change, playback follows the clock change. If a selected start or end time is skipped by the clock change, choose a different time.

Playback updates about every two seconds. After the first frame, it requests a one-second fade; the light's control mode may shorten or skip that fade.

Previews use geometric sunrise and sunset while terrain data loads in the background. When the terrain profile becomes available, the next playback frame can use terrain-aware times without restarting.

A preview can show scheduled sleep lighting without changing the sleep-mode switch or triggering the schedule.

Starting a new preview replaces the current one, even across different controllers. Lights left out of the new preview return to adapting to the current time. Turning off a controller ends the preview for its attached lights. Previews do not persist across Home Assistant restarts.
