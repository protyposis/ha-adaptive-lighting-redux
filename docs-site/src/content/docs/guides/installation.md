---
title: Installation
description: Install and update Adaptive Lighting Redux through the Home Assistant Marketplace or manually.
---

Adaptive Lighting Redux is a Home Assistant **custom integration**. It is installed alongside HA's built-in integrations and updated separately.

## Requirements

- Home Assistant ≥ **2026.11.0**
- At least one light already set up in Home Assistant that supports dimming or adjustable color.

No extra Python packages are required. If you choose a [visible sunrise or sunset anchor](../solar-events/#visible-sunrise-and-visible-sunset), an internet connection is needed to fetch the horizon profile unless it is already cached.

:::info[Release cadence]
A new stable release is published twice a month, on the **1st and 3rd Monday**, whenever there are new features or fixes to ship. Urgent fixes may be released sooner.
:::

## Install through the Marketplace (recommended)

[![Open Adaptive Lighting Redux in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=protyposis&repository=ha-adaptive-lighting-redux&category=integration)

1. Open the link above as a Home Assistant administrator. If prompted, accept the Marketplace notice, [connect GitHub](https://www.home-assistant.io/integrations/marketplace/#connecting-github), and confirm adding the custom repository.
2. On the repository page, select **Install**, review the version, and confirm.
3. Continue to [First setup](../setup/). If the Marketplace asks you to restart, follow the repair under **Settings → System → Repairs** before opening setup.

If the link doesn't open your instance, go to **Settings → Marketplace → Add from link** and enter `https://github.com/protyposis/ha-adaptive-lighting-redux`. If asked for the type, select **Integration**.

If you already installed Redux through HACS, [Home Assistant migrates the installation and its update entity automatically](https://www.home-assistant.io/integrations/marketplace/#coming-from-hacs).

## Install manually

1. Download and extract **Source code (zip)** from the [latest stable release](https://github.com/protyposis/ha-adaptive-lighting-redux/releases/latest).
2. Copy the `custom_components/adaptive_lighting_redux/` folder into the `custom_components/` folder inside your Home Assistant configuration directory. Create `custom_components/` if needed. The manifest should end up at `<config>/custom_components/adaptive_lighting_redux/manifest.json`.
3. **Restart Home Assistant**.

## Verify the install

If setup didn't open automatically, use the button below or search for **Adaptive Lighting Redux** under **Settings → Devices & services → Add integration**. Continue with [First setup](../setup/). If the integration doesn't appear after any requested restart, check **Settings → System → Logs** for `adaptive_lighting_redux` and see the [Debugging guide](../debugging/).

[![Start Adaptive Lighting Redux setup in Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=adaptive_lighting_redux)

## Update

When a new release is published:

- **Marketplace:** open **Settings → Updates**, select the Adaptive Lighting Redux update, and install it. Restart Home Assistant to apply the update; the Marketplace creates a restart repair.
- **Manual:** replace the `custom_components/adaptive_lighting_redux/` folder with the new version and restart Home Assistant.

Existing controllers and lights are preserved across updates — your configuration lives in HA's config-entry storage, not inside the integration directory.

## Preview releases

PRs may have preview releases attached as GitHub pre-releases (`v0.0.0-pr.<N>.<shortsha>`).

:::caution
Previews are for testing and are deleted when the PR is closed. Make a Home Assistant backup before installing one so you can restore the working version and configuration together.
:::

1. Under **Settings → Devices & services → Marketplace**, open the Adaptive Lighting Redux device page. Enable the **Pre-release** entity if needed, then turn on the switch.
2. On the repository's Marketplace page, open the **⋮** menu and select **Install another version**. Select the preview tag if it is available and install it.
3. Restart Home Assistant if prompted.

## Uninstall

See [Removal](../removal/) to remove controllers and integration files. You can also clear the cached horizon profile.
