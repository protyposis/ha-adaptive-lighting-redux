---
title: Installation
description: Install Adaptive Lighting Redux via HACS or manually.
---

Adaptive Lighting Redux is a Home Assistant **custom integration**. It is installed alongside HA's built-in integrations and updated separately.

## Requirements

- Home Assistant ≥ **2026.11.0**
- A working internet connection when first using a [visible sunrise or sunset anchor](./solar-events/#visible-sunrise-and-visible-sunset) without a cached PVGIS horizon profile.

No extra Python packages are required — Adaptive Lighting Redux only depends on libraries that already ship with Home Assistant (`astral`, `voluptuous`).

:::info[Release cadence]
A new stable release is published twice a month, on the **1st and 3rd Monday**, whenever there are new features or fixes to ship. Urgent fixes may be released sooner.
:::

## Install via HACS (recommended)

[![Open HACS repository on My Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=protyposis&repository=ha-adaptive-lighting-redux&category=integration)
[![Add integration to My Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=adaptive_lighting_redux)

1. Click **Open HACS repository** to add this custom repository to HACS.
2. Search for **Adaptive Lighting Redux** in the HACS integrations list and click **Download**.
3. **Restart Home Assistant** (Settings → System → Restart).
4. Click **Add integration** to start setup.

After restart, continue with [First setup](../setup/).

:::note
The initial baseline tag `v0.1.0` was created manually when the automated workflow was first set up. All subsequent versions are tagged automatically by the release workflow.
:::

## Install manually

1. Download the latest release from the [GitHub repository](https://github.com/protyposis/ha-adaptive-lighting-redux).
2. Copy the `custom_components/adaptive_lighting_redux/` folder into your Home Assistant configuration directory (so the path on disk becomes `<config>/custom_components/adaptive_lighting_redux/`).
3. **Restart Home Assistant**.

## Verify the install

After restarting, the integration should be available under **Settings → Devices & Services → Add Integration**. Search for *Adaptive Lighting Redux*. If it does not appear, check **Settings → System → Logs** for errors mentioning `adaptive_lighting_redux` and consult the [Debugging guide](../debugging/).

## Update

When a new release is published:

- **HACS:** open the integration in HACS and click **Update**, then restart Home Assistant.
- **Manual:** replace the `custom_components/adaptive_lighting_redux/` folder with the new version and restart Home Assistant.

Existing controllers and lights are preserved across updates — your configuration lives in HA's config-entry storage, not inside the integration directory.

## Preview releases

PRs may have preview releases attached as GitHub pre-releases. The tag starts with the version in the PR's manifest, followed by the PR number and commit, for example `v2.0.0-pr.23.g1a2b3c4`.
HACS shows the preview tag as the installed version. Home Assistant still sees the version declared in the manifest.

To enable preview visibility in HACS:
1. Open the integration in HACS.
2. Click the menu (⋮) in the top right.
3. Choose **Show beta versions** and toggle it on.

Previews then appear in the version dropdown.

:::caution
Previews are for manual testing only. They are deleted automatically when the PR is closed — never pin a production install to a preview version.
:::

To install a specific preview:
1. In the HACS version dropdown, select the entry matching the tag linked in the PR.
2. Click **Install**.
3. **Restart Home Assistant**.

To roll back from a preview, select the latest stable version in the dropdown, install it, and restart Home Assistant.

## Uninstall

See [Removal](../removal/) for a clean teardown that also clears device-registry entries and the cached horizon profile.
