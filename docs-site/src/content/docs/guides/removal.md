---
title: Removal
description: Remove a missing light or uninstall Adaptive Lighting Redux.
---

## Remove a missing light

When a managed light no longer exists in Home Assistant, go to **Settings → System → Repairs**,
open **Adaptive Lighting Redux: missing light**, and submit the repair. Home Assistant removes the
light from its controller and deletes the associated helper entities. If you also listed the light in YAML, remove it
there so it isn't re-added when Home Assistant restarts.

An offline light that Home Assistant still knows about stays attached. If a missing light returns
before you confirm, the repair clears and keeps your settings.

## 1. Remove every controller

If you configured any controllers in YAML, remove the `adaptive_lighting_redux` configuration first so Home Assistant doesn't import them again on restart.

Go to **Settings → Devices & services → Adaptive Lighting Redux → ⋮ → Delete** for each controller.

Deleting a controller automatically:

- Detaches every light.
- Removes every `switch.alx_*` and `sensor.alx_*` entity created by that controller.
- Clears manual-control flags for the attached lights.

Your underlying `light.*` entities are **not** affected — they belong to their original integrations (Hue, Zigbee2MQTT, Tradfri, etc.).

If Home Assistant reports that Adaptive Lighting Redux could not unload, restart Home Assistant to clear the failed unload state.

## 2. Remove the integration files

### Marketplace

Go to **Settings → Marketplace → Adaptive Lighting Redux → ⋮ → Uninstall** and confirm. If you accepted the uninstall prompt when deleting the last controller, the files are already removed.

Restart Home Assistant if prompted.

### Manual installs

```bash
rm -rf <config>/custom_components/adaptive_lighting_redux/
```

Restart Home Assistant.

## 3. Optional: clear the horizon cache

The PVGIS horizon profile is cached at:

```
<config>/.storage/adaptive_lighting_redux/pvgis_<lat>_<lon>.csv
```

This cache is small (a few KB), and its filename includes your coordinates. To remove it:

```bash
rm -rf <config>/.storage/adaptive_lighting_redux/
```

## 4. Verify

After uninstalling and restarting if prompted, check that:

- The integration no longer appears in **Settings → Devices & Services**.
- No `switch.alx_*` or `sensor.alx_*` entities remain in **Developer Tools → States**.
- Your lights respond to manual control again without any visible adaptation.
