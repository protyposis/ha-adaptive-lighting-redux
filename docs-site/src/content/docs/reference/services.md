---
title: Services
description: Service calls exposed by Adaptive Lighting Redux.
---

Adaptive Lighting Redux exposes two services. Most workflows do not need them — the per-light and per-controller switches and automatic manual-control detection cover normal use.

## `adaptive_lighting_redux.set_schedule`

Override today's wake and/or sleep time for the brightness ramp. Each field clears automatically when its time is reached. Pass `null` to revert to the configured default.

### Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `entity_id` | list of controller config-entry ids | **yes** | The controllers to apply the schedule override to. |
| `wake_time` | time (HH:MM:SS) | no | Shift the morning brightness ramp to target this time. Pass `null` to clear. |
| `sleep_time` | time (HH:MM:SS) | no | Shift the evening brightness ramp to target this time. Pass `null` to clear. |
| `auto_sleep_mode` | boolean | no | When `true`, automatically switches to sleep mode at `sleep_time` and back at the shifted morning ramp start. Clears with the wake override. |
| `permanent` | boolean | no | When `true`, writes the provided values to the controller's persistent configuration instead of applying them as a temporary override. Changes will show up in the controller options UI. |

### Examples

Override tonight's sleep time and enable automatic sleep mode:

```yaml
service: adaptive_lighting_redux.set_schedule
data:
  entity_id: 01HZK4N9V8JBQ1S5W7XYZ0EXAMPLE
  sleep_time: "23:30:00"
  auto_sleep_mode: true
```

Clear a wake override:

```yaml
service: adaptive_lighting_redux.set_schedule
data:
  entity_id: 01HZK4N9V8JBQ1S5W7XYZ0EXAMPLE
  wake_time: null
```

Permanently update the controller's daily wake time:

```yaml
service: adaptive_lighting_redux.set_schedule
data:
  entity_id: 01HZK4N9V8JBQ1S5W7XYZ0EXAMPLE
  wake_time: "07:30:00"
  permanent: true
```

### Behavior

- **Persistence:** Schedule overrides (when `permanent` is `false`) persist across Home Assistant restarts. They are stored to disk and reloaded on startup, and still auto-clear at the next morning or evening boundary.
- **Auto-clearing:** `wake_time` clears once the overridden wake time is reached. `sleep_time` clears once the overridden sleep time is reached.
- **Auto sleep mode:** If `auto_sleep_mode` is enabled, the integration will toggle the controller's sleep mode switch for you at the overridden times.
- **Config priority:** These values override the `wake_time` and `sleep_time` set in the controller configuration for the current day only.

## `adaptive_lighting_redux.set_manual_control`

Mark lights as manually controlled (pausing adaptation) or return them to automatic control.

You must specify `entity_id`, `controller_id`, or both. When both are given, the targets are unioned.

Both `set_schedule` and `set_manual_control` require at least one target managed by Adaptive Lighting Redux. Unmanaged targets in a mixed selection are ignored; a selection with no managed lights returns an error.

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
