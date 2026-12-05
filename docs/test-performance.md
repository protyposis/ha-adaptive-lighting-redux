# Test Performance Analysis

These measurements predate the move to Home Assistant's official `pytest-homeassistant` plugin.

## Summary

Unit tests on this machine were dominated by pytest plugin auto-discovery, not
by the test code. The default `scripts/test-unit` path disables pytest plugin
autoload and explicitly loads `pytest_asyncio.plugin`, which keeps the command
fast and deterministic. The normal autoload path still passes, but it is much
slower because it pulls in expensive third-party plugins — especially
`pytest-homeassistant-custom-component` — that unit tests do not need.
Integration tests in this benchmark loaded the full plugin and paid the one-time
HA import cost.

| Scenario | Result |
|---|---|
| Normal autoload unit tests | 686 passed, 80.03 s pytest / 2m10.271s wall |
| Optimized unit tests (`scripts/test-unit -q`) | 686 passed, 13.60 s pytest / 55.691 s wall |
| Integration tests (`scripts/test-integration -q`) | 122 passed, ~16 s wall (warm cache) |

Measurements taken on Python 3.14.2, uv venv, repo root.

## Root cause (unit tests)

Every package installed in the venv that registers a `pytest11` entry point is
auto-loaded by pytest before collection. The relevant entry points in this
venv include:

```
homeassistant            -> pytest_homeassistant_custom_component.plugins
asyncio                  -> pytest_asyncio.plugin
xdist, picked, unordered, anyio, timeout,
github_actions_annotate_failures, socket, cov, freezer,
syrupy, respx, aiohttp, requests_mock
```

The `homeassistant` entry point is the expensive one: importing
`pytest_homeassistant_custom_component.plugins` transitively imports
`homeassistant.bootstrap`, which pulls the full HA stack (`config_entries`,
`aiohttp_client`, `zeroconf`, `network`, `auth`, `recorder`, `frontend`,
`hass_nabucasa`, …). Cumulative cost on this box: ~19 s.

Unit tests don't need any of that — they exercise pure-Python modules from
`custom_components/adaptive_lighting_redux/` with a `SimpleNamespace`-mocked
`hass`. The plugin is paid for and unused.

### Heaviest HA submodule imports (cumulative, from `python -X importtime`)

| Module | Time |
|---|---|
| `homeassistant.config_entries` | 6.75 s |
| `homeassistant.helpers.aiohttp_client` | 6.13 s |
| `homeassistant.components.zeroconf` | 5.63 s |
| `homeassistant.helpers.network` | 4.30 s |
| `homeassistant.data_entry_flow` | 2.87 s |
| `homeassistant.core` | 2.64 s |
| `homeassistant.setup` | 2.02 s |

These are unavoidable once anything in our integration is imported (our code
legitimately depends on `homeassistant.components.light`, `helpers.entity`,
etc.). The win comes from not *also* importing the full HA fixture stack via
the autoloaded test plugin.

## Default path

```bash
scripts/test-unit
```

This is the standard local and CI path. It uses:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest -p pytest_asyncio.plugin \
    tests/ --ignore=tests/integration
```

That is the default because it retains the measured speedup while preserving
the async-test plugin we still need.

## Why this is justified

Measured on this repo and machine:

- Normal autoload: 686 passed, pytest 80.03s, real 2m10.271s
- Optimized command: 686 passed, pytest 13.60s, real 55.691s

The optimized form is the default because it cuts startup time by more than
half, avoids nondeterministic plugin autoload differences between environments,
and only loads the one extra plugin our async unit tests require.

`pytest_asyncio.plugin` is loaded explicitly only because autoload is disabled;
without it, `async def test_*` would not run under `asyncio_mode = "auto"`.

This is wired into:

- `scripts/test-unit` — local and CI default.
- `scripts/check` — the unit-test step delegates to `scripts/test-unit`.

`scripts/test-integration` and the CI integration-test step keep autoload on for
the official plugin's `hass` fixture and other Home Assistant test fixtures.

## Why not the previous ideas (lazy shim / persistent daemon)

The earlier draft of this doc proposed a lazy-import shim around the phacc
plugin and/or a long-lived test daemon. Both would have required ~50–150
lines of code, an allowlist of phacc fixtures, and version-bump risk. The
plugin-autoload toggle achieves the same wall-time win for unit tests with a
single environment variable and zero new code paths.

The daemon idea could still help integration-test iteration (paying the HA
import cost once per session instead of once per `pytest` invocation), but at
~9 s warm we are no longer bottlenecked there. Revisit only if integration
test count grows significantly.

## CI vs local timing

CI's "9 s unit / 3 s integration" pytest-step durations match what is
achievable locally with a warm filesystem cache. Cold runs on either side pay
the same HA import tax. No further optimization is currently warranted.
