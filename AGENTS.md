# Agent Instructions — Adaptive Lighting Redux

## Project Overview

Home Assistant custom integration (`custom_components/adaptive_lighting_redux`).  
Python ≥ 3.14.2 · uv · ruff · pyright · pytest

## Repository Layout

```
custom_components/adaptive_lighting_redux/   # Integration source
tests/                                 # Unit tests (no HA instance needed)
tests/integration/                     # Integration tests (runnable locally via scripts/test-integration)
config/                                # HA dev config (config/* gitignored except configuration.yaml)
config/configuration.yaml             # Pre-configured dev instance: 4 template lights + 2 AL profiles
scripts/setup                          # Creates .venv + syncs deps from uv.lock (pyproject.toml)
scripts/develop                        # Launches HA dev instance against config/
scripts/test-integration               # Creates .venv-integration + runs integration tests
```

## Environment Setup

```bash
scripts/setup          # creates .venv, installs all deps from uv.lock + compiled HA deps
source .venv/bin/activate
```

Use `python3` (not `python`). The interpreter is Python 3.14.2. A C compiler (`g++`) is required for the first run — HA's `assist_satellite` component pulls in `pymicro-vad` and `pyspeex-noise` which must be compiled.

## Definition of Done

A task is **not complete** until ALL five checks pass with zero errors:

```bash
# 1. Lint
python3 -m ruff check custom_components/ tests/

# 2. Type check
python3 -m pyright custom_components/ tests/ --pythonversion 3.14

# 3. Format (check only — do not suppress failures)
python3 -m ruff format --check custom_components/ tests/

# 4. Unit tests
python3 -m pytest tests/ --ignore=tests/integration -q

# 5. Integration tests
scripts/test-integration -q
```

Run all five before declaring work finished. Fix every error; do not suppress with `# noqa`, `# type: ignore`, or `# pyright: ignore` unless the suppression is for a known HA metaclass pattern (see below).

## Code Conventions

- Follow existing patterns in the file you are editing.
- `ruff format` is the single source of truth for style — do not hand-format.
- Imports sorted by `ruff` (isort-compatible). Never add a `# noqa: I001`.
- Type annotations required on all public functions and methods.
- No `Any` annotations. No `# type: ignore`. No `@ts-ignore` equivalents.
- No bare `except:` or empty `except Exception: pass`.

## Known Pyright Suppressions (Approved)

These two inline suppressions are intentional and must not be removed:

| Location | Suppression | Reason |
|---|---|---|
| `config_flow.py:155` | `# pyright: ignore[reportGeneralTypeIssues, reportCallIssue]` | HA `ConfigFlow(domain=DOMAIN)` uses a metaclass `__init_subclass__` pattern pyright cannot see through |

Every file in `custom_components/` and `tests/` carries a `# pyright: ...` header line suppressing rules that fire due to missing HA stubs. **Do not add new rules to those lines** — if pyright fires a new error, fix the code instead.

## Integration Tests

Integration tests in `tests/integration/` run against a real in-process Home Assistant instance via `pytest-homeassistant-custom-component`. No devcontainer or running daemon required.

```bash
scripts/test-integration          # first run: ~2 min (installs homeassistant==2026.4.4)
scripts/test-integration -q       # subsequent runs: ~1 s
scripts/test-integration -k name  # filter by name
```

The script uses the same `.venv/` as the dev environment (Python 3.14). Run `scripts/setup` once to create it.

## Services

| Service | Description |
|---|---|
| `adaptive_lighting_redux.apply` | Force-apply current adaptive values to one or more lights |
| `adaptive_lighting_redux.set_manual_control` | Enable/disable manual-control lock for specific lights |

## Configuration Architecture

- **Level 1 — Profile** (`ConfigEntry`): global settings (temperature range, brightness range, curve, offsets, sleep mode, intervals).
- **Level 2 — Light** (`ConfigSubentry`): per-bulb overrides and device workarounds.

## Dependency Policy

No new `requirements` entries in `manifest.json`. All runtime dependencies must already be bundled with Home Assistant (`homeassistant`, `astral`, `voluptuous`). Dev-only packages go in `pyproject.toml` under `[dependency-groups] dev`.
