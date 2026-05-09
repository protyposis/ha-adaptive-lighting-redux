# Gold Scale Audit — Adaptive Lighting Redux

Audit of the integration against Home Assistant's [integration quality scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/) Bronze → Gold tiers, with a focus on **documentation** completeness for the Starlight site under `docs-site/`.

Reference: <https://www.home-assistant.io/docs/quality_scale/>

## Summary

| Tier | Status | Blockers |
|---|---|---|
| Bronze | ✅ Met | — |
| Silver | ✅ Met | — |
| Gold | ⚠️ Mostly met | 1 item (strict typing) |
| Platinum | ⛔ Not met | 1 item (strict typing) |

The documentation site itself is **complete** for Gold-tier prose requirements. Repairs flow, CI workflow, and async HTTP via the HA-managed `aiohttp` session have all landed. The only remaining gap is the project-wide pyright suppression headers, which exist because Home Assistant ships no public type stubs — `manifest.json` therefore claims **silver** for now.

## Bronze

| Requirement | Status | Notes |
|---|---|---|
| `config_flow: true` in manifest | ✅ | `manifest.json:4` |
| User-friendly config flow with selectors | ✅ | `config_flow.py` uses `EntitySelector`, `NumberSelector`, `SelectSelector` throughout |
| Supports unloading/reloading without restart | ✅ | `async_unload_entry` and `async_setup_entry` clean up dispatcher subs and timers |
| Entities use translation keys | ✅ | `sensor.py:25`, `switch.py:31,37,43` all set `translation_key` |
| Test coverage exists | ✅ | `tests/` and `tests/integration/` present, runnable via `scripts/test-integration` |
| `iot_class` set | ✅ | `local_push` |
| Documentation: installation steps | ✅ | `guides/installation.md` |
| Documentation: configuration steps | ✅ | `guides/setup.md`, `guides/controllers.md`, `guides/light-customization.md` |

## Silver

| Requirement | Status | Notes |
|---|---|---|
| Logs problems with actionable messages | ✅ | `controller.py`, `interceptor.py` log at appropriate levels |
| Errors during setup raise `ConfigEntryNotReady` / `ConfigEntryError` | ✅ | `async_setup_entry` re-raises after cleanup; `async_add_light` skips empty entity ids and `seed_from_ha_state` is guarded against missing state |
| Reauth flow if applicable | N/A | No credentials |
| Brand assets | ✅ | `custom_components/.../brand/` provides icon-light/dark; favicon and Starlight logo wired |
| Documentation: troubleshooting section | ✅ | `guides/debugging.md` covers logs, diagnostics dump, common issues |
| Documentation: removal instructions | ✅ | `guides/removal.md` |

**Manifest claim:** `"quality_scale": "silver"` (`manifest.json`). Repairs flow detects the missing-light condition at runtime and surfaces a one-click fix.

## Gold

| Requirement | Status | Notes |
|---|---|---|
| Diagnostics download | ✅ | `diagnostics.py` returns full controller + per-light state, sun events, horizon profile |
| Repairs flow for known migration / fixable issues | ✅ | `repairs.py` detects orphaned light subentries (missing entity) and offers a one-click removal flow |
| Discovery if applicable | N/A | Manual config only |
| Stable entity unique IDs | ✅ | Subentry-id-based (`{subentry_id}_al_status`, `{subentry_id}_light`); survive renames |
| Devices grouped under controller | ✅ | `device_helpers.controller_device_info` + `bind_to_light_device` |
| Strict typing | ⚠️ | `pyright` is configured strict but several files carry blanket `# pyright: reportUnknownXxx=false` headers due to missing HA stubs. Acceptable per AGENTS.md but blocks the strict-typing rule |
| Documentation: every option documented | ✅ | `guides/controllers.md` lists every controller-level option with defaults; `guides/light-customization.md` lists every per-light override |
| Documentation: every service documented | ✅ | `reference/services.md` covers `set_manual_control` |
| Documentation: every entity documented | ✅ | `reference/sensors-switches.md` covers all 4 entity types and every status sensor state |
| Documentation: data update strategy explained | ✅ | `guides/setup.md` and `guides/debugging.md` describe push interception + interval refresh |
| Documentation: known limitations | ✅ | Documented per page (e.g. light-groups one-controller rule, manual-control reset behavior, polar-region horizon fallback) |
| CI runs the 5 DoD checks | ✅ | `.github/workflows/ci.yml` runs ruff lint, pyright, ruff format, unit tests, integration tests on every push and PR |
| Sensor states translated | ✅ | All 7 `al_status` states (`adapting_all`, `adapting_brightness`, `adapting_color`, `paused`, `idle`, `disabled`, `unsupported`) covered in `translations/en.json` |

**Blockers for Gold:**

1. Resolve the project-wide pyright suppression headers. Until then `manifest.json` claims `silver`, not `gold`.

## Platinum

| Requirement | Status | Notes |
|---|---|---|
| Asynchronous dependencies only | ✅ | `astral` is sync and pure-Python (negligible cost); `horizon.py` is async-native via `aiohttp` |
| Web session injected via HA | ✅ | `horizon_cache.py` obtains the session via `aiohttp_client.async_get_clientsession(hass)` and passes it to `async_fetch_pvgis_horizon` |
| Strict typing across the board | ⛔ | Same blanket-suppression issue as Gold |

**Blockers for Platinum:**

1. Resolve typing suppressions.

## Documentation completeness against scale rules

The Starlight site (`docs-site/`) covers every Gold-tier documentation requirement:

- ✅ Installation (HACS + manual)
- ✅ Configuration (controller and per-light)
- ✅ Every option documented with defaults
- ✅ Every service documented
- ✅ Every entity documented
- ✅ Removal instructions
- ✅ Troubleshooting / debugging
- ✅ Known limitations
- ✅ Privacy / external network access
- ✅ Migration from upstream integration
- ✅ Architecture overview (linked to repo `AGENTS.md`)

## Recommended next steps

1. Resolve pyright suppression headers (requires HA stubs or per-file targeted suppressions) to unlock Gold and Platinum claims.
2. Add an integration-level test that exercises the repairs flow end-to-end (orphaned subentry → issue created → fix flow removes subentry).
3. Address the pre-existing `tests/integration/test_room_color_normalization.py::test_room_clamp_disabled_when_flag_off` failure (time-of-day-dependent expectation) so the CI workflow runs fully green.
