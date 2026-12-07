---
title: Comparison
description: Compare Adaptive Lighting Redux with the original Adaptive Lighting integration.
---

Adaptive Lighting Redux (ALX) is a from-scratch alternative to the original [Adaptive Lighting](https://github.com/basnijholt/adaptive-lighting) (AL) integration. It solves the same broad problem, but it is not a drop-in replacement: the configuration model, entity IDs, services, and some behavior are different.

If AL already works well for your setup, there is no urgent reason to switch. Use this page to decide whether ALX's model fits the problems you want to solve, then read the [migration guide](../migration/) before running both integrations on the same lights.

## Side-by-side comparison

| Area | Adaptive Lighting | Adaptive Lighting Redux |
|---|---|---|
| Project model | Original integration configured as one adaptive lighting switch group per set of lights. | From-scratch alternative configured as one controller plus one subentry per attached light. |
| Setup flow | Lights are assigned to an AL switch group through YAML or the options flow. | Create a controller, then attach individual lights through **Add light** on the controller device page. |
| Main entities | Creates a master switch, sleep-mode switch, adapt-brightness switch, adapt-color switch, and a sensor for each switch group. | Creates a controller master switch, controller sleep-mode switch, per-light enable switch, and per-light adaptation-status sensor. |
| Brightness and color toggles | Brightness and color adaptation are toggled by separate helper switches. | Per-light adaptation is toggled as a whole; brightness-vs-color pausing is handled by manual-control detection. |
| Turn-on behavior | Adapts on an interval and on state changes after intercepting light service calls. | Injects adaptive values directly into `light.turn_on` and `light.toggle`; already-on lights are refreshed on the update interval. |
| Visible two-step risk | A light may briefly turn on at its previous value before the adaptive update lands. | Turn-on values are included in the same service call, so the light starts at the adaptive target when possible. |
| Manual control | Manual takeover pauses adaptation for the light until it is reset by service call, off/on, or configured reset behavior. | Default mode pauses only the adjusted attribute: changing brightness can leave color temperature adapting, and changing color can leave brightness adapting. |
| Manual-control modes | Uses options such as `take_over_control`, `pause_all`, `pause_changed`, `detect_non_ha_changes`, and `autoreset_control_seconds`. | Uses `adapt_all`, `adapt_partial`, and `adapt_none` at the controller level, with optional per-light overrides. |
| Services | Provides `apply`, `set_manual_control`, and `change_switch_settings`. | Provides `set_manual_control` and `set_schedule`; persistent settings are changed through the config UI. |
| Solar schedule | Uses sunrise/sunset offsets and brightness modes such as default, linear, and tanh. | Uses a single circadian curve with configurable daylight bounds, ramp bounds, and 18 selectable solar anchors. |
| Offset units | Sunrise and sunset offsets are configured in seconds. | Solar anchor offsets are configured in minutes. |
| Light groups | A light group can be part of an AL switch-group configuration. | Groups selected in **Add light** are expanded into individual light subentries; runtime group turn-on adapts each member through its owning controller. |
| Per-light customization | Adaptation settings apply to the whole switch group. Lights that need different settings go in separate groups, even if a group contains only one light. | Lights on one controller can override their own brightness and color temperature ranges, control mode, and manual-control behavior. |
| Status visibility | One sensor reports adaptive lighting state for the switch group. | One status sensor per light reports whether it is adapting, paused, idle, disabled, suspended, or unsupported, plus diagnostic attributes. |
| Migration | Existing AL configuration stays separate. | No automatic migration; create controllers and attach lights again, then disable AL for those same lights. |

## When ALX is a better fit

ALX is most useful when you want immediate adaptive turn-on values, per-light configuration, per-attribute manual-control behavior, richer solar anchors, or clearer per-light diagnostics. One controller is often enough for a whole home: start with shared defaults and [override settings for individual lights](../light-customization/) as needed. Add separate controllers when rooms need different morning or evening transition times, or when you want to toggle sleep mode separately.

## When to stay on AL

Stay on AL if your current setup is stable, your automations depend on AL's existing entities or services, or you need a drop-in replacement without reconfiguring lights. ALX can run alongside AL, but do not attach the same light to both integrations at the same time because both integrations will try to manage the same `light.turn_on` calls.

## Related pages

- [Migration](../migration/) explains how to move an existing AL setup.
- [First setup](../setup/) explains the controller and light-subentry model.
- [Controller options](../controllers/) lists ALX controller-level options.
- [Manual control](../manual-control/) explains per-attribute pause behavior.
- [Services](../../reference/services/) lists the ALX service API.
