# Home Assistant integration quality audit

**Reviewed December 6, 2026.** This audit applies the 54 rules of the [Home Assistant integration quality scale](https://contributors.home-assistant.io/core/quality-scale/rules/) to Adaptive Lighting Redux as a custom integration.

## Bronze — 20 rules

| Rule | Status | Evidence or next step |
|---|---|---|
| `action-setup` | Meets | Actions register in `__init__.py::async_setup` and remain registered when controllers unload. |
| `appropriate-polling` | N/A | Lights are event-driven. The default 90-second tick recalculates and applies settings; it does not poll lights. |
| `brands` | Meets | The integration ships `brand/icon.png` and `brand/icon@2x.png`. |
| `common-modules` | Meets | No data coordinator or cross-platform entity base; shared device helpers and dispatch logic already have their own modules. |
| `config-flow` | Meets | UI flow, selectors and field descriptions; `data` holds controller identity and import metadata, `options` holds tuning. |
| `config-flow-test-coverage` | Meets | CI enforces 100% line coverage for `config_flow.py`. Tests verify recovery from errors and assert unique IDs. |
| `dependency-transparency` | N/A | No extra integration requirements in `manifest.json`; runtime imports are supplied by Home Assistant. |
| `docs-actions` | Meets | The actions reference covers both actions with fields and examples. |
| `docs-conditions` | N/A | No integration-specific automation conditions. |
| `docs-high-level-description` | Meets | README and docs homepage explain the purpose and how it works with HA lights. |
| `docs-installation-instructions` | Meets | The installation guide covers prerequisites and installation steps. |
| `docs-removal-instructions` | Meets | Removal guide covers controllers, files and optional cache cleanup. |
| `docs-triggers` | N/A | No integration-specific automation triggers. |
| `entity-event-setup` | Meets | Entities subscribe on add and release both dispatcher and deferred-binding callbacks on removal. |
| `entity-unique-id` | Meets | Entry and subentry IDs give controller and light helpers stable unique IDs. |
| `has-entity-name` | Meets | Switches and sensors opt in. |
| `runtime-data` | Meets | Controller runtime belongs to the typed config entry; cross-entry registries and caches are shared via `hass.data`. |
| `test-before-configure` | N/A | A controller is configured locally and has no mandatory remote endpoint or credentials; attach lights separately. |
| `test-before-setup` | N/A | No mandatory device connection; missing lights and solar data are handled as degraded operation. A failed optional PVGIS request should not block the controller. |
| `unique-config-entry` | Meets | Current names are checked on setup and rename. Stable entry IDs are retained and original YAML import keys are preserved. |

## Silver — 10 rules

| Rule | Status | Evidence or next step |
|---|---|---|
| `action-exceptions` | Meets for actionable errors | Both actions use translated `ServiceValidationError` for invalid targets. Schedule write errors propagated by Home Assistant are translated. |
| `config-entry-unloading` | Meets | Platforms, timers, workaround tasks, and deferred listeners unload. Both actions still work after reload. |
| `docs-configuration-parameters` | Meets | Controllers and Light customization guides describe tuning, defaults and overrides. |
| `docs-installation-parameters` | Meets | First setup documents the controller name and light selector and links the guides for initial tuning fields. |
| `entity-unavailable` | Meets | Attached-light status follows its light. Adaptive-value sensors go unavailable on solar suspension and refresh on recovery. Configuration switches still control local settings. |
| `integration-owner` | Meets | `@protyposis` is in the manifest. |
| `log-when-unavailable` | Meets | Logs light availability, solar suspension and retryable PVGIS failure/recovery transitions. |
| `parallel-updates` | Meets | Sensor, switch, and light declare `PARALLEL_UPDATES = 0`. |
| `reauthentication-flow` | N/A | No account or authentication. |
| `test-coverage` | Checked in CI | The stable HA test job enforces more than 95% line coverage in every module. |

## Gold — 21 rules

| Rule | Status | Evidence or next step |
|---|---|---|
| `devices` | Meets | A controller is a named service device; per-light helpers join the underlying device where it exists. |
| `diagnostics` | Coordinate redaction verified | Config-entry downloads omit explicit coordinates and raw PVGIS request errors. They keep names, solar times and terrain samples for troubleshooting; the guide asks users to review those details before sharing. |
| `discovery` | Meets for Redux's scope | New registered lights can be offered for attachment once a UI controller exists. The integrations that own those lights handle network discovery. |
| `discovery-update-info` | N/A | No network address to store or update. |
| `docs-data-update` | Meets | First setup and Controllers explain turn-on interception, the update interval and refreshes. |
| `docs-examples` | Meets | The Sleep mode guide has a wake-up automation; the actions reference includes working-call examples. |
| `docs-known-limitations` | Meets | Light groups, Manual control, Solar events and Debugging describe limitations and fallbacks. |
| `docs-supported-devices` | Meets | Light customization documents the supported capabilities and on/off-only behavior; Control modes covers device-specific workarounds. |
| `docs-supported-functions` | Meets | Sensors & switches and the actions reference describe generated entities and what they do. |
| `docs-troubleshooting` | Meets | Debugging covers diagnostics, logs and common problems. |
| `docs-use-cases` | Meets | The docs homepage, light customization and sleep guides give practical uses. |
| `dynamic-devices` | Meets for Redux's scope | When the user attaches a light or accepts a discovery suggestion, Redux creates its helpers without a reload. |
| `entity-category` | Meets | Configuration switches and diagnostic sensors declare categories. |
| `entity-device-class` | Meets | Status uses `ENUM`. HA has no color-temperature sensor class, and its physical `TEMPERATURE` class can convert Kelvin to Celsius or Fahrenheit, so the lighting target remains a fixed Kelvin reading. |
| `entity-disabled-by-default` | Meets | Both optional adaptive-value sensors default to disabled. The status sensor is the primary feedback for an attached light. |
| `entity-translations` | Meets | Sensor and switch translation keys have English strings in `translations/en.json`. |
| `exception-translations` | Meets for defined user errors | Services and Repairs use translation keys in `translations/en.json`. Use the same approach for any additional user-facing failure cases. |
| `icon-translations` | Meets | `icons.json` contains the integration's icon overrides. |
| `reconfiguration-flow` | Meets | Controller and light attachment can be reconfigured; existing entries are updated. |
| `repair-issues` | Meets | Missing lights create a translated Repair that removes the stale attachment after confirmation. |
| `stale-devices` | Meets | Missing-light Repair removes the config subentry and its helpers; the owning light integration retains its device. Both removal and offline-vs-missing behavior are tested. |

## Platinum — 3 rules

| Rule | Status | Evidence or next step |
|---|---|---|
| `async-dependency` | Meets | No separate device client library. PVGIS uses async `aiohttp`; disk access and terrain calculations run off the event loop. |
| `inject-websession` | Meets | `horizon_cache.py` supplies Home Assistant's shared `async_get_clientsession(hass)` to the PVGIS client. |
| `strict-typing` | Meets | CI runs strict mypy on all integration files. |
