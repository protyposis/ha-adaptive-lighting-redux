# Test Performance Analysis

## Problem

`scripts/test-integration` is dominated by Python interpreter / module-import
startup, not by the tests themselves. Iterating on a single change means
waiting ~35 s per run even though the test work is sub-second.

## Measurements (Python 3.14, uv venv, repo root)

| Scenario | Wall time | Notes |
|---|---|---|
| `scripts/test-integration -q` (70 tests) | **~35 s** | ~10 s tests + ~25 s startup |
| Single integration file (2 tests) | **~35 s** | 1.2 s tests, rest is startup |
| `pytest --collect-only` on 1 file | **~37.8 s** | "0.16 s collected" — collection itself is fast; imports dominate |
| `pytest -n auto` (xdist, 8 workers) | **~78 s** | **WORSE** — every worker pays the 25 s import tax |
| `uv run pytest …` vs activated venv | +~15 s | `uv run` resolution overhead per invocation |
| `import pytest_homeassistant_custom_component` | 0.14 s | Plugin module itself is cheap |
| `from pytest_homeassistant_custom_component.common import async_test_home_assistant` | **26.8 s** | **Bottleneck** |

Inside that 26.8 s, the heavy hitter is `homeassistant.bootstrap` (~15 s),
which transitively pulls:

- `homeassistant.components.recorder` → `boto3` (~2.5 s)
- `hass_nabucasa` (~3.9 s)
- `homeassistant.components.frontend` (~0.9 s)
- the full aiohttp / auth / history stack

## Root Cause

`pytest_homeassistant_custom_component/plugins.py` imports the full HA stack at
module top level. As a pytest plugin it is loaded during pytest startup —
*before* test collection — so every `pytest` invocation, even
`--collect-only`, pays the 25 s cost.

`pytest-xdist` makes things worse because the cost is multiplied by the worker
count (each worker re-imports the plugin in its own process).

## Options

### A. Persistent test daemon (best wall-clock win, larger lift)

Keep a single Python process alive that has already imported HA, and run tests
inside it on demand. Two flavors:

1. **`pytest --looponfail` / `pytest-watch`** — built-in, but still re-runs in
   the same process; doesn't survive editor restarts and re-imports modules
   on file change anyway.
2. **Custom daemon** — long-lived process (e.g. socket-controlled) that on
   request:
   - reloads only the changed `custom_components.adaptive_lighting_redux.*`
     modules (not HA),
   - re-runs `pytest.main([...])` against `tests/integration`.

   Hot iteration drops to ~2 s (test runtime + module reload). Cold start is
   still 25 s (paid once per session).

   Cost: a `scripts/test-daemon` runner + a `scripts/test-integration` shim
   that prefers the daemon if alive, falls back to a fresh process. ~150
   lines. Risk: stale module state if HA-internal modules are touched
   (rare in this repo — HA itself isn't being edited).

### B. Lazy-import shim for the phacc plugin (smaller lift, smaller win)

Wrap `pytest_homeassistant_custom_component` in a thin local plugin that
defers HA imports until a fixture is actually requested. Implementation:

- A repo-local `tests/integration/_phacc_lazy.py` that registers fixture
  *names* but resolves them via `importlib.import_module(...)` on first use.
- Replace `pytest_plugins = ["pytest_homeassistant_custom_component"]` in
  `tests/integration/conftest.py` with the lazy shim.

Effect: `--collect-only` and "no integration tests selected" runs become
near-instant. Tests that *do* use `hass` still pay ~25 s once per process.

Combined with `pytest -k unit_only_pattern` this lets unit-test-only
invocations skip the cost entirely. Doesn't help when actually running
integration tests.

Cost: ~50 lines. Risk: phacc upgrades may add new fixtures the shim doesn't
forward; needs an allowlist + a test that the shim covers everything phacc
exports.

### C. Both (recommended)

A + B together gives:

- **Cold integration run**: ~25 s (one-time) → ~12 s test runtime → ~37 s,
  same as today.
- **Subsequent integration run via daemon**: ~2 s.
- **Unit-only invocations** (no `hass` fixture): ~1 s (lazy import skips the
  HA load entirely).

This matches the iteration speed of pure Python projects. Cold cost is paid
once when the daemon is started (e.g. at the beginning of a coding session).

## Non-options (rejected)

- **`pytest-xdist`**: 35 s → 78 s. Killed by per-worker import cost.
- **Trim `homeassistant.bootstrap` imports**: requires patching upstream HA
  or phacc. Brittle across HA version bumps.
- **Skip integration tests in CI**: not acceptable per user constraint
  ("deleting is not an option").
- **Move integration tests to unit tests**: would lose the realism of running
  against an actual `hass` instance.

## Recommendation

Implement **Option C** in two PRs:

1. **PR1 — lazy shim (Option B)**: low risk, immediate win for unit-only
   invocations and `--collect-only`.
2. **PR2 — daemon (Option A)**: hot-iteration speedup for integration tests.
   Ship as `scripts/test-daemon` + an opt-in env var
   (`AL_TEST_DAEMON=1 scripts/test-integration`) so CI still uses fresh
   processes.

Estimated effort: PR1 ~half a day; PR2 ~one day including daemon protocol +
fallback path + smoke tests.
