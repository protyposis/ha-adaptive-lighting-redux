---
title: Installation
description: Install Adaptive Lighting Redux via HACS or manually.
---

Adaptive Lighting Redux is a Home Assistant **custom integration**. It is installed alongside HA's built-in integrations and updated separately.

## Requirements

- Home Assistant ≥ **2026.3.0**
- A working internet connection on first start (the integration fetches a [PVGIS horizon profile](./solar-events/#visible-sunrise-and-visible-sunset) for your location and caches it).

No extra Python packages are required — Adaptive Lighting Redux only depends on libraries that already ship with Home Assistant (`astral`, `voluptuous`).

## Install via HACS (recommended)

1. Open **HACS** in Home Assistant.
2. Click the menu (⋮) in the top right and choose **Custom repositories**.
3. Add the repository URL `https://github.com/protyposis/adaptive-lighting-redux` with the category **Integration** and click **Add**.
4. Search for **Adaptive Lighting Redux** in the HACS integrations list and click **Download**.
5. **Restart Home Assistant** (Settings → System → Restart).

After restart, continue with [First setup](../setup/).

## Install manually

1. Download the latest release from the [GitHub repository](https://github.com/protyposis/adaptive-lighting-redux).
2. Copy the `custom_components/adaptive_lighting_redux/` folder into your Home Assistant configuration directory (so the path on disk becomes `<config>/custom_components/adaptive_lighting_redux/`).
3. **Restart Home Assistant**.

## Verify the install

After restarting, the integration should be available under **Settings → Devices & Services → Add Integration**. Search for *Adaptive Lighting Redux*. If it does not appear, check **Settings → System → Logs** for errors mentioning `adaptive_lighting_redux` and consult the [Debugging guide](../debugging/).

## Update

When a new release is published:

- **HACS:** open the integration in HACS and click **Update**, then restart Home Assistant.
- **Manual:** replace the `custom_components/adaptive_lighting_redux/` folder with the new version and restart Home Assistant.

Existing controllers and lights are preserved across updates — your configuration lives in HA's config-entry storage, not inside the integration directory.

## Uninstall

See [Removal](../removal/) for a clean teardown that also clears device-registry entries and the cached horizon profile.
