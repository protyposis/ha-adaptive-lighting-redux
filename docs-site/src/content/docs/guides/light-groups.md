---
title: Light groups
description: Auto-split behavior, cross-controller groups, and edge cases.
---

Adaptive Lighting Redux **never attaches a light-group entity directly** to a controller. Groups are stateless aggregations in Home Assistant and adaptive values must be computed per-bulb, so the integration always operates on individual member lights.

## Auto-split on Add

When you pick a light entity in the **Add lights** flow that turns out to be a group, the flow:

1. Recursively expands the group to its leaf light entity IDs (groups can contain groups).
2. Skips members already attached to *any* controller (cross-controller, not just this one).
3. Routes to the **Confirm lights to add** step, summarizing which members will be added and which will be skipped.
4. On submission, programmatically creates **one subentry per new member**.

Possible outcomes:

| Outcome | Result |
|---|---|
| Some/all members are new | Subentries are created for the new members; the flow ends with *Added N light(s) to this controller.* |
| All members are already attached to this controller | Flow ends with *All selected lights are already configured.* |
| All members are already attached to **other** controllers | Flow ends with a list of which members belong to which controller. Move/delete those subentries first if you want to attach them here. |

Auto-created subentries are minimal: only `{light_entity_id, workaround=auto}` is stored. Per-light overrides are not bulk-applied — set them individually via **Reconfigure** afterwards.

## Reconfigure does *not* auto-split

The **Reconfigure** action on an existing subentry deliberately does **not** auto-split. Mutating one subentry into N is not a sensible reconfigure operation, so picking a group entity in reconfigure raises *"You tried to add a light group, which is not supported"*. Delete the subentry first, then add the group again to trigger the auto-split flow.

## Cross-controller groups at runtime

You can keep using HA light groups in dashboards and automations even when their members live across multiple Adaptive Lighting controllers. When you call `light.turn_on` on a group:

1. Home Assistant expands the group to its members.
2. Adaptive Lighting's interceptor sees one `light.turn_on` per member (or one batched call HA splits internally) and looks up the **owning controller for each member**.
3. Each member is adapted using its own controller's settings.

So a group containing *Living room* (controller A) and *Hallway* (controller B) lights will adapt the living-room bulbs against A's curve and the hallway bulbs against B's curve, in the same `light.turn_on` call. There is no "group controller" — the bulbs are always the unit of adaptation.

## Why groups are not first-class

A light group does not have a real `supported_color_modes` of its own; it advertises the union (or intersection, depending on HA version) of its members. Treating the group as one adaptive light would force the adaptation engine to either pick the lowest-common-denominator capability or send commands that some members reject. Per-bulb subentries avoid that ambiguity completely.

## Removing a member

Deleting a subentry detaches the underlying light. Restoring it is a normal **Add lights** flow — pick the entity ID directly or pick a parent group it still belongs to.

## Caveats

- Empty groups, or groups whose members all dropped offline, abort with *no usable members*.
- A circular group definition (group A contains group B contains group A) is rejected during expansion. Fix the group in HA before retrying.
- Auto-split runs in the **Add lights** flow only. You will not see the *Confirm lights to add* dialog when adding a single non-group light.
