---
title: Migration
description: Compare Adaptive Lighting and Adaptive Lighting Redux, then move your lights and automations.
---

You can keep [Adaptive Lighting](https://github.com/basnijholt/adaptive-lighting) installed while you try Adaptive Lighting Redux (ALX). Move one group of lights at a time, and let only one integration adapt those lights. ALX does not import your Adaptive Lighting settings or reuse its helper entities.

## What changes when you switch

**Shared daily cycle, individual light settings.** In Adaptive Lighting, each switch group applies one set of adaptation settings to all its lights. Lights that need different settings go in separate groups. In ALX, the controller sets the daily cycle and provides defaults. Each attached light follows that cycle and inherits the defaults, but you can [override settings for that light](../light-customization/), such as its brightness or color temperature range. That’s why one controller is often enough for a whole home.

Add separate controllers when rooms need different morning or evening transition times, or when you want to toggle sleep mode separately.

| If you use… | Adaptive Lighting | Adaptive Lighting Redux |
|---|---|---|
| Separate brightness and color switches | Each group has separate switches for brightness and color adaptation. | ALX has one adaptation switch per attached light, with no separate brightness and color switches. |
| Manual adjustments | Pauses both brightness and color by default. You can configure it to pause only the attribute you changed. A configurable timeout can reset manual control. | Pauses only the attribute you changed by default. You can configure it to pause both or keep adapting both. Turning a light off resets manual control. |
| Actions in automations | `apply` runs adaptation on demand, and `change_switch_settings` changes group settings. | Neither action has a direct equivalent. ALX has `set_schedule` for wake and sleep times. Both integrations have `set_manual_control`, but the targets differ. |
| A custom daily rhythm | Choose a brightness mode (`default`, `linear`, or `tanh`) and set sunrise and sunset offsets in seconds. | Use a circadian curve with 18 solar anchors, configurable daylight and ramp lengths, and offsets in minutes. The AL brightness modes are not available. |
| Light groups | Add a group as one entity and adapt it as a unit. | Adding a Home Assistant light group attaches its members individually. You can still turn on the group as usual, and each light adapts according to its own controller. |
| Firmware quirks | Configure options globally for the group, such as sending brightness and color in separate commands. | ALX recognizes supported devices, such as IKEA Tradfri and Kajplats bulbs, and automatically applies the appropriate workaround to those lights only. No extra configuration is needed for recognized devices. |
| Adaptation status | The main switch exposes adaptation details as attributes for the group. | Each attached light has its own [adaptation status sensor](../../reference/sensors-switches/). |

**Which kind of group should I use?** For individual adaptation, use a [Home Assistant light group](../light-groups/) and attach its members to ALX. To adapt an external group as a single light, attach the group entity instead of its members, as long as it appears in Home Assistant as one light (for example, a Zigbee2MQTT group). If ALX only sees the member lights turn on after the fact, such as when a Zigbee remote controls the group, it can adapt them only after Home Assistant reports them as on. You may see a separate brightness or color adjustment.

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

To disable ALX for every light on a controller, turn off the controller’s **Adaptive lighting** switch. To disable ALX for only some lights, turn off the **Adaptive lighting** switch on each of those lights instead. Then turn the original Adaptive Lighting switch back on and restore or re-enable the original automations.
