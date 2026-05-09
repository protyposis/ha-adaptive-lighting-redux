# Gold Scale Audit — Adaptive Lighting Redux

Audit of the integration against Home Assistant's [integration quality scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/) Bronze → Gold tiers, with a focus on **documentation** completeness for the Starlight site under `docs-site/`.

Reference: <https://www.home-assistant.io/docs/quality_scale/>

## Summary

| Tier | Status | Blockers |
|---|---|---|
| Bronze | ✅ Met | — |
| Silver | ⚠️ Partially met | 2 items |
| Gold | ⚠️ Partially met | 4 items |
| Platinum | ⛔ Not met | 1 item |

The documentation site itself is **complete** for Gold-tier prose requirements. The remaining gaps are code/process items that documentation cannot fix on its own.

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
| Errors during setup raise `ConfigEntryNotReady` / `ConfigEntryError` | ⚠️ | **Not verified end-to-end.** Need an explicit test for the case where a managed light entity is missing at startup |
| Reauth flow if applicable | N/A | No credentials |
| Brand assets | ✅ | `custom_components/.../brand/` provides icon-light/dark; favicon and Starlight logo wired |
| Documentation: troubleshooting section | ✅ | `guides/debugging.md` covers logs, diagnostics dump, common issues |
| Documentation: removal instructions | ✅ | `guides/removal.md` |

**Blockers for Silver:**

1. Add explicit test that a missing light entity at controller startup does not raise an unhandled exception.
2. Audit all `async_setup_entry` paths to confirm they raise `ConfigEntryNotReady` rather than logging and returning `False` for transient failures.

## Gold

| Requirement | Status | Notes |
|---|---|---|
| Diagnostics download | ✅ | `diagnostics.py` returns full controller + per-light state, sun events, horizon profile |
| Repairs flow for known migration / fixable issues | ⛔ | **Not implemented.** No `repairs.py` |
| Discovery if applicable | N/A | Manual config only |
| Stable entity unique IDs | ✅ | Subentry-id-based (`{subentry_id}_al_status`, `{subentry_id}_light`); survive renames |
| Devices grouped under controller | ✅ | `device_helpers.controller_device_info` + `bind_to_light_device` |
| Strict typing | ⚠️ | `pyright` is configured strict but several files carry blanket `# pyright: reportUnknownXxx=false` headers due to missing HA stubs. Acceptable per AGENTS.md but worth tracking |
| Documentation: every option documented | ✅ | `guides/controllers.md` lists every controller-level option with defaults; `guides/light-customization.md` lists every per-light override |
| Documentation: every service documented | ✅ | `reference/services.md` covers `set_manual_control` |
| Documentation: every entity documented | ✅ | `reference/sensors-switches.md` covers all 4 entity types and every status sensor state |
| Documentation: data update strategy explained | ✅ | `guides/setup.md` and `guides/debugging.md` describe push interception + interval refresh |
| Documentation: known limitations | ✅ | Documented per page (e.g. light-groups one-controller rule, manual-control reset behavior, polar-region horizon fallback) |

**Blockers for Gold:**

1. **Implement a `repairs` flow** for at least one user-fixable condition (e.g. a managed light entity that no longer exists in the entity registry).
2. Decide on a position re: blanket pyright suppressions — Gold expects strict typing without project-wide rule disables.
3. Verify entity translations cover every state. `sensor.py` returns 7 states (`adapting_all`, `adapting_brightness`, `adapting_color`, `paused`, `idle`, `disabled`, `unsupported`); confirm `translations/en.json` has all 7.
4. Add a CI check that runs all 5 Definition-of-Done commands (per `AGENTS.md`) on every PR.

## Platinum

| Requirement | Status | Notes |
|---|---|---|
| Asynchronous dependencies only | ✅ | `astral` is sync but called via `hass.async_add_executor_job` for the heavy paths (`horizon.py`) |
| Web session injected via HA | ⚠️ | `horizon.py` should use `aiohttp_client.async_get_clientsession(hass)` rather than constructing its own session. **Verify.** |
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

1. **Build site locally** and link-check: `cd docs-site && npm install && npm run build`.
2. Implement a `repairs.py` flow for missing-entity recovery.
3. Audit `horizon.py` for HA-managed `aiohttp` session usage.
4. Add CI workflow running the 5 DoD checks.
5. Once repairs flow lands, re-audit and bump quality scale claim in `manifest.json`.
