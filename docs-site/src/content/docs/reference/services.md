---
title: Services
description: Service calls exposed by Adaptive Lighting Redux.
---

Adaptive Lighting Redux exposes a single service. Most workflows do not need it — the per-light and per-controller switches and automatic manual-control detection cover normal use.

## `adaptive_lighting_redux.set_manual_control`

Mark lights as manually controlled (pausing adaptation) or return them to automatic control.

You must specify `entity_id`, `controller_id`, or both. When both are given, the targets are unioned.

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

See the [manual control guide](/adaptive-lighting-redux/guides/manual-control/) for how this interacts with the interceptor and the per-attribute (brightness vs. color) tracking.
