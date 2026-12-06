# Home Assistant integration quality audit

**Reviewed December 6, 2026.** Adaptive Lighting Redux adjusts lights already set up in Home Assistant. Each controller adapts lights when they turn on and refreshes lights that are already on. This review assumes a typical single Home Assistant instance with multiple controllers and attached lights.

The [quality scale](https://contributors.home-assistant.io/core/quality-scale/rules/) has four cumulative tiers and 54 rules. The Marketplace does not award these tiers to custom integrations; Home Assistant displays them as **Custom**. Internal, Legacy, and No score are classifications outside the four tiers. Treat the results below as a Core-readiness benchmark. For the documentation rules, “Meets” means the content exists in this project; a Core submission would need the equivalent on home-assistant.io.

## Priorities

1. **Action lifecycle:** `controller.py` calls `async_unload_services` when the last controller unloads. The next reload does not execute the integration's `async_setup` again, so automations can lose both Redux actions. Keep domain actions registered for the life of the integration and let the existing handler validation reject calls without a loaded target. Change the integration test that currently expects removal to cover reload and the translated validation error.
2. **Controller identity:** the initial flow uses `al_controller_<name>` as its unique ID, but Options and Reconfigure change only the title. Rename `Kitchen` to `Dining`, then a new `Dining` can pass the ID check while a new `Kitchen` is still blocked. Keep IDs stable for existing entries and check current titles across UI setup, rename, and YAML import; test both names after a rename. Simulated entries need a separate identity namespace.
3. **Config-flow coverage:** line coverage is **95.81%** in `config_flow.py`; Bronze requires **100%**, recovery tests for every form error, and unique-ID assertions. Start with stale discovery offers, concurrent attachment during split confirmation, and missing invalid-input cases. Other modules all exceed Silver's **95% per-module** threshold: **97.17%** overall (959 tests, Home Assistant 2026.12.0). CI does not collect coverage today. Add a per-module check if the project wants to keep these targets.
4. **Listener lifetime:** the fallback `bind_to_light_device()` in `device_helpers.py` and `_async_update_subentry_title()` in `__init__.py` subscribe until a state event arrives. If the light never publishes state before unload, those listeners can outlive their entity or entry. Tie the deferred work to the owning lifecycle and test unload before the first state event.
5. **Optional PVGIS reliability and diagnostics:** `horizon_cache.py` checks the filesystem on the event loop and remembers request failures until a Core config change or a cache teardown. A temporary outage can leave visible anchors on fallback indefinitely. Perform disk access in the executor, expire failed lookups, and log first failure and recovery once. Before encouraging public diagnostic uploads, omit or anonymize home-identifying names/IDs and review the combination of exact solar event times and terrain samples, which can reveal location even though explicit coordinate keys are redacted.
6. **Core API compatibility:** `hass_utils.py` wraps a shared light service using private `hass.services._services` and re-registers the saved handler on teardown. A competing wrapper installed later can be overwritten on unload. The Zigbee2MQTT workaround likewise copies private MQTT light properties. Keep testing the minimum, current, and preview HA versions; add a coexistence regression for the interceptor and discuss a supported hook with Core maintainers before pursuing Core inclusion.

## Bronze — 20 rules

| Rule | Status | Evidence or next step |
|---|---|---|
| `action-setup` | Gap | Actions register in `__init__.py::async_setup`, but disappear on last controller unload. See priority 1. |
| `appropriate-polling` | N/A | Lights are event-driven. The default 90-second tick recalculates and applies settings; it does not poll lights. |
| `brands` | Core gap | The project ships correctly sized `brand/icon.png` and `icon@2x.png`, which meets the Marketplace asset requirement. For Core, submit the square artwork to `home-assistant/brands`; a separate logo is optional for square artwork. |
| `common-modules` | Meets | No data coordinator or cross-platform entity base; shared device helpers and dispatch logic already have their own modules. |
| `config-flow` | Meets | UI flow, selectors and field descriptions; `data` holds controller identity and import metadata, `options` holds tuning. |
| `config-flow-test-coverage` | Gap | 95.81%, with uncovered paths. See priority 3. |
| `dependency-transparency` | N/A | No extra integration requirements in `manifest.json`; runtime imports are supplied by Home Assistant. |
| `docs-actions` | Meets | The actions reference covers both actions with fields and examples. |
| `docs-conditions` | N/A | No integration-specific automation conditions. |
| `docs-high-level-description` | Meets | README and docs homepage explain the purpose and how it works with HA lights. |
| `docs-installation-instructions` | Meets | Installation guide covers prerequisites, Marketplace and manual setup; publishing the site is still needed. |
| `docs-removal-instructions` | Meets | Removal guide covers controllers, files and optional cache cleanup. |
| `docs-triggers` | N/A | No integration-specific automation triggers. |
| `entity-event-setup` | Gap | Dispatcher listeners are tied to entities; deferred light-device binding is not. See priority 4. |
| `entity-unique-id` | Meets | Entry/subentry IDs back controller and light helpers; simulated lights use configured IDs. |
| `has-entity-name` | Partial | Production switches and sensors opt in. `SimulatedLightDevice` still uses a full name. If kept in the shipped integration, use device naming and check for ID changes. |
| `runtime-data` | Meets | Controller runtime belongs to the typed config entry; cross-entry registries and caches are shared via `hass.data`. |
| `test-before-configure` | N/A | A controller is configured locally and has no mandatory remote endpoint or credentials; attach lights separately. |
| `test-before-setup` | N/A | No mandatory device connection; missing lights and solar data are handled as degraded operation. A failed optional PVGIS request should not block the controller. |
| `unique-config-entry` | Gap | Duplicate checks work at initial creation; rename can leave the uniqueness check tied to an old name. See priority 2. |

## Silver — 10 rules

| Rule | Status | Evidence or next step |
|---|---|---|
| `action-exceptions` | Partial | Both actions raise translated `ServiceValidationError` for invalid targets while registered. Keep them available through reload; at the action boundary also verify schedule storage failures surface as useful HA errors. |
| `config-entry-unloading` | Partial | Platforms, timers and workaround tasks unload; action registration and deferred listeners still need lifecycle fixes. |
| `docs-configuration-parameters` | Meets | Controllers and Light customization guides describe tuning, defaults and overrides. |
| `docs-installation-parameters` | Meets | First setup documents the controller name and light selector and links the guides for initial tuning fields. |
| `entity-unavailable` | Partial | The status sensor follows the source light's availability. A controller's configuration switches can remain usable offline, but adaptive-value sensors can keep a stale value when solar geometry is suspended. Clear or mark the computed readings unavailable through the dispatcher on suspension and verify recovery. |
| `integration-owner` | Meets | `@protyposis` is in the manifest. |
| `log-when-unavailable` | Partial | Controller logs light availability transitions and solar suspension/recovery. The optional PVGIS path does not recover automatically after a request failure. See priority 5. |
| `parallel-updates` | Meets | Sensor, switch, and light declare `PARALLEL_UPDATES = 0`. |
| `reauthentication-flow` | N/A | No account or authentication. |
| `test-coverage` | Meets in this run | Every module above 95% line coverage; no ongoing CI measurement. |

## Gold — 21 rules

| Rule | Status | Evidence or next step |
|---|---|---|
| `devices` | Meets | A controller is a named service device; per-light helpers join the underlying device where it exists. Deferred binding needs the lifecycle fix above. |
| `diagnostics` | Partial | Config-entry dumps and coordinate-key redaction exist. Review location proxies and home-identifying labels before treating these downloads as ready for public sharing. |
| `discovery` | Meets for Redux's scope | New registered lights can be offered for attachment once a UI controller exists. The integrations that own those lights handle network discovery. |
| `discovery-update-info` | N/A | No network address to store or update. |
| `docs-data-update` | Meets | First setup and Controllers explain turn-on interception, the update interval and refreshes. |
| `docs-examples` | Meets | The Sleep mode guide has a wake-up automation; the actions reference includes working-call examples. |
| `docs-known-limitations` | Meets | Light groups, Manual control, Solar events and Debugging describe limitations and fallbacks. |
| `docs-supported-devices` | Meets | Light customization documents the supported capabilities and on/off-only behavior; Control modes covers device-specific workarounds. |
| `docs-supported-functions` | Meets | Sensors & switches and the actions reference describe generated entities and what they do. |
| `docs-troubleshooting` | Meets | Debugging covers diagnostics, logs and common problems. |
| `docs-use-cases` | Meets | The docs homepage, light customization and sleep guides give practical uses. |
| `dynamic-devices` | Meets for Redux's scope | Redux creates helpers when a light is accepted or attached without a reload. Do not silently take control of every newly registered light; document this consent requirement in a Core review. |
| `entity-category` | Meets | Configuration switches and diagnostic sensors declare categories. |
| `entity-device-class` | Partial | Status correctly uses `ENUM`. Check using `TEMPERATURE` for the controller's Kelvin sensor against HA's unit conversion behavior and preserve the intended color-temperature reading. |
| `entity-disabled-by-default` | Meets | Both optional adaptive-value sensors default to disabled. The status sensor is the primary feedback for an attached light. |
| `entity-translations` | Meets for user-facing helpers | Sensor and switch keys have shipped English strings. A Core port needs `strings.json`; reduce the scope of simulated lights or review their naming separately. |
| `exception-translations` | Meets for defined user errors | Services and Repairs use translation keys in `translations/en.json`. Use the same approach for any additional user-facing failure cases. |
| `icon-translations` | Meets | `icons.json` contains the integration's icon overrides. |
| `reconfiguration-flow` | Meets | Controller and light attachment can be reconfigured; existing entries are updated. |
| `repair-issues` | Meets | Missing lights create a translated Repair that removes the stale attachment after confirmation. |
| `stale-devices` | Meets | Missing-light Repair removes the config subentry and its helpers; the owning light integration retains its device. Both removal and offline-vs-missing behavior are tested. |

## Platinum — 3 rules

| Rule | Status | Evidence or next step |
|---|---|---|
| `async-dependency` | Meets in principle | No separate device client library. PVGIS uses async `aiohttp`; Astral does local calculation. Address the synchronous filesystem check in `HorizonCache` before claiming the path is fully nonblocking. |
| `inject-websession` | Meets | `horizon_cache.py` supplies Home Assistant's shared `async_get_clientsession(hass)` to the PVGIS client. |
| `strict-typing` | Partial | Strict mypy runs on all integration files and passes. Explicit `Any` and a `type: ignore` remain, for example in `diagnostics.py` and `horizon_cache.py`. Use concrete result and callback types; a Core port also needs `.strict-typing` and typed config-entry signatures throughout. No project-wide HA stub layer is needed to start. |
