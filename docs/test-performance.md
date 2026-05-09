# Test Performance Analysis

## Summary

Unit tests on this machine were dominated by pytest plugin auto-discovery, not
by the test code. Disabling pytest's plugin autoload and only loading
`pytest_asyncio.plugin` explicitly cuts the unit-test wall time roughly in
half. Integration tests still need the full
`pytest-homeassistant-custom-component` plugin and pay a one-time HA import
cost regardless.

| Scenario | Before | After |
|---|---|---|
| `scripts/test-unit -q` (481 tests) | 37.6 s wall / 18.4 s pytest | **11.2 s wall / 7.8 s pytest** |
| `scripts/test-integration -q` (79 tests) | ~35 s | ~9 s (warm fs cache) |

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

## Solution

Two equivalent invocations:

```bash
# scripts/test-unit (preferred)
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 uv run pytest \
    -p pytest_asyncio.plugin \
    tests/ --ignore=tests/integration

# CI workflow step
env: { PYTEST_DISABLE_PLUGIN_AUTOLOAD: "1" }
run: uv run pytest -p pytest_asyncio.plugin tests/ --ignore=tests/integration -q
```

`pytest_asyncio.plugin` must be loaded explicitly because
`asyncio_mode = "auto"` (in `pyproject.toml`) requires it to translate
`async def test_*` into runnable coroutines.

This is wired into:

- `scripts/test-unit` — local convenience.
- `scripts/check` — step 4 delegates to `scripts/test-unit`.
- `.github/workflows/ci.yml` — same env var on the unit-test step.

`scripts/test-integration` and CI step 5 deliberately keep autoload on; the
integration suite uses fixtures (`hass`, `enable_custom_integrations`) provided
by `pytest_homeassistant_custom_component.plugins`.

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
