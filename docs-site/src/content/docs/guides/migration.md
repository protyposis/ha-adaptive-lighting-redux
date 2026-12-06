---
title: Migrating from Adaptive Lighting
description: Move your lights and automations from Adaptive Lighting to Adaptive Lighting Redux.
---

You can keep [Adaptive Lighting](https://github.com/basnijholt/adaptive-lighting) installed while you try Adaptive Lighting Redux (ALX). Move one group of lights at a time, and let only one integration adapt those lights. ALX does not import your Adaptive Lighting settings or reuse its helper entities.

## What changes when you switch

| If you use… | Adaptive Lighting | Adaptive Lighting Redux |
|---|---|---|
| Separate brightness and color switches | Each group has separate switches for brightness and color adaptation. | ALX has one adaptation switch per attached light, with no separate brightness and color switches. |
| Manual adjustments | The default pauses both brightness and color adaptation. `pause_changed` can pause just the attribute you changed. | The default pauses only the attribute you changed. You can also pause both or keep adapting. |
| Actions in automations | `apply` runs adaptation on demand, and `change_switch_settings` changes group settings. | Neither action has a direct equivalent. ALX has `set_schedule` for wake and sleep times. Both integrations have `set_manual_control`, but the targets differ. |
| A custom daily rhythm | Choose a brightness mode (`default`, `linear`, or `tanh`) and set sunrise and sunset offsets in seconds. | Use a circadian curve with 18 solar anchors, configurable daylight and ramp lengths, and offsets in minutes. The AL brightness modes are not available. |
| Different settings for individual lights | Adaptation settings are configured for the group. | Attached lights inherit controller settings and can override their own ranges, manual-control behavior, and control mode. |

See the [full comparison](../comparison/) for more detail.

## Move one group of lights

1. Note the lights and settings you want to carry over, especially brightness and color temperature limits, sleep settings, and schedule offsets.
2. [Install ALX](../installation/) and [create a controller](../setup/#create-a-controller). Start with the defaults or set the [controller options](../controllers/) that matter to you. If you copy sunrise or sunset offsets, enter them in minutes.
3. Turn off the original Adaptive Lighting main switch for that group. Pause any automations that could turn it back on. Leave the original configuration in place so you can switch back.
4. On the ALX controller’s device page, select **Add light** and attach the lights you’re moving. Turn one off and back on in Home Assistant and check its [adaptation status](../../reference/sensors-switches/).

## Update your automations and dashboards

Replace references to Adaptive Lighting’s switches and sensors with the [ALX entities](../../reference/sensors-switches/) that serve the same purpose, such as the controller’s main switch or sleep mode switch. Use the actual entity IDs shown in Home Assistant.

Review any automation that calls an `adaptive_lighting.*` action. ALX actions are not drop-in replacements: check the [actions reference](../../reference/services/) for supported actions and targets before changing a call. Test the updated automations before moving the next group.

Once you’re happy with ALX, you can remove the old Adaptive Lighting configuration for the lights you moved.

## Switch back if needed

Turn off the ALX controller before turning the original Adaptive Lighting switch back on, then restore or re-enable the original automations.
