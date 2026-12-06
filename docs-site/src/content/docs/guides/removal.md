---
title: Removal
description: Remove a missing light or uninstall Adaptive Lighting Redux.
---

## Remove a missing light

When a managed light no longer exists in Home Assistant, go to **Settings → System → Repairs**,
open **Adaptive Lighting Redux: missing light**, and submit the repair. Home Assistant removes the
light's ALX subentry and its ALX helper entities. If you also listed the light in YAML, remove it
there so it isn't re-added when Home Assistant restarts.

An offline light that Home Assistant still knows about stays attached. If a missing light returns
before you confirm, the repair clears and keeps your settings.

## 1. Remove every controller

**Settings → Devices & Services → Adaptive Lighting Redux → ⋮ → Delete** for each controller entry.

Deleting a controller automatically:

- Removes every attached light subentry.
- Removes every `switch.alx_*` and `sensor.alx_*` entity created by that controller.
- Releases the lights so another integration (or another Redux controller) can claim them.

Your underlying `light.*` entities are **not** affected — they belong to their original integrations (Hue, Zigbee2MQTT, Tradfri, etc.).

If Home Assistant reports that Adaptive Lighting Redux could not unload, restart Home Assistant to clear the failed unload state.

## 2. Restore manual control state

If you used `set_manual_control` to flag specific lights, those flags live in memory only and are cleared when the controller is removed. Nothing else to do.

## 3. Remove the integration files

### HACS

HACS → Integrations → **Adaptive Lighting Redux** → ⋮ → **Remove**.

Then restart Home Assistant.

### Manual installs

```bash
rm -rf <config>/custom_components/adaptive_lighting_redux/
```

Restart Home Assistant.

## 4. Optional: clear the horizon cache

The PVGIS horizon profile is cached at:

```
<config>/.storage/adaptive_lighting_redux/pvgis_<lat>_<lon>.csv
```

This cache is small (a few KB), and its filename includes your coordinates. To remove it:

```bash
rm -rf <config>/.storage/adaptive_lighting_redux/
```

## 5. Verify

After restart, check that:

- The integration no longer appears in **Settings → Devices & Services**.
- No `switch.alx_*` or `sensor.alx_*` entities remain in **Developer Tools → States**.
- Your lights respond to manual control again without any visible adaptation.
