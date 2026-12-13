# Agent Instructions — Adaptive Lighting Redux

Use this file as the compact routing contract. It intentionally uses semantic anchors and links to detailed project contracts under [`docs/agent/`](docs/agent/). Expand those docs only when the task touches that area.

## Project Snapshot

Home Assistant custom integration: `custom_components/adaptive_lighting_redux`.

Stack: Python ≥ 3.14.2 · uv · ruff · mypy · pytest.

Key paths:

```text
custom_components/adaptive_lighting_redux/   # integration source
tests/                                       # unit tests, no HA instance needed
tests/integration/                           # in-process HA integration tests
config/configuration.yaml                    # dev HA config: simulated lights + AL controllers
docs-site/src/content/docs/                  # published user docs
docs/                                        # internal/developer notes, not published
scripts/setup                                # create venv and sync deps
scripts/develop                              # launch HA dev instance
scripts/restart-ha                           # restart HA dev instance
scripts/test-unit                            # unit tests
scripts/test-integration                     # integration tests
```

Environment activation: source `scripts/env` before running Python/uv commands directly (e.g., `source scripts/env && python ...` or `source scripts/env && uv run ...`). Do not invoke `uv` directly.

Documentation rule: user-visible behavior, semantics, entities, services, or configuration changes require the matching published page under `docs-site/src/content/docs/`. Internal notes go under `docs/`, never `docs-site/`.

User-facing terminology: users create Adaptive Lighting controllers and attach lights to them. Use “controller” and “attached light” in UI text and documentation. Use “subentry” for implementation details or when quoting a Home Assistant UI label.

## Core Operating Contract

- Use **Definition of Done**: `scripts/check` must pass before completion. Details: [`docs/agent/testing.md`](docs/agent/testing.md).
- Use targeted-test-first workflow when fixing or writing tests, then run the full suite.
- Use a controlled clock for [time-dependent tests](docs/agent/testing.md#time-dependent-tests).
- Use **Plain English + BLUF** for communication and **Conventional Commits** when explicitly asked to commit.
- Preserve project contracts: schema parity, dispatcher state propagation, layered HA boundary, lightweight adapter, event-loop-only mutation, and atomic workaround cancellation.
- Do not replace detailed project rules with vague anchors such as “best practices”; link the relevant contract instead.

## Hard Rules

- No `Any` annotations. No `# type: ignore`. No `# noqa` except documented approved cases. Keep mypy exceptions scoped to the documented test modules and error codes.
- Type annotations are required on all functions and methods.
- No bare `except:` and no empty `except Exception: pass`.
- No dead code. Reuse code. Prefer functional code over classes. Keep KISS and DRY.
- No imports inside functions or methods.
- `ruff format` is the source of truth; imports are sorted by ruff/isort. Never add `# noqa: I001`.
- No new runtime dependencies in `manifest.json`; runtime deps must already ship with Home Assistant.
- No HA imports in pure computation modules.
- No registry, device, area, or room graph walks per tick. Cache derived results and define invalidation.
- Runtime state visible to entities must publish a dispatcher event.
- HA event callbacks must mutate state and schedule tasks only on the event loop.
- When replacing an in-flight workaround task, do not `await` between `cancel_inflight()` and `set_inflight_task()`.
- Do not rewrite valid Python 3.14 syntax such as `except TypeError, ValueError:`. See [`docs/agent/typing.md`](docs/agent/typing.md).

## Change Matrix

| If you change | Also update / verify |
|---|---|
| Behavior, services, entities, semantics, or config visible to users | `docs-site/src/content/docs/` |
| Controller config field | `config_flow.py`, `__init__.py` `CONTROLLER_SCHEMA`, and `tests/test_yaml_schema.py` |
| Pure computation | unit tests |
| HA boundary behavior | integration tests under `tests/integration/` |
| Service interception, dispatcher events, registry/room caching, config updates, subentries, or runtime entity state | integration tests plus relevant unit tests |
| Performance-sensitive registry/room behavior | cache invalidation regression test |
| Runtime behavior while this agent started HA | restart HA via the marker workflow in [`docs/agent/dev-instance.md`](docs/agent/dev-instance.md) |
| Threading/listener registration | verify the event-loop mutation contract in [`docs/agent/concurrency.md`](docs/agent/concurrency.md) |

## Testing Contract

Do not declare work complete until:

```bash
scripts/check
```

passes with zero errors. It runs ruff check, mypy (strict on integration source, standard checks on tests), ruff format check, JSON format check, unit tests, and integration tests.

When fixing or writing a test, run the targeted test first:

```bash
scripts/test-unit -k test_name -q
scripts/test-integration -k test_name -v
```

Fix all pytest warnings. Do not suppress errors unless the suppression is documented in [`docs/agent/typing.md`](docs/agent/typing.md).

## Architecture Anchors

Detailed contracts: [`docs/agent/architecture-contracts.md`](docs/agent/architecture-contracts.md), [`docs/agent/concurrency.md`](docs/agent/concurrency.md).

- **Layered HA boundary:** pure modules remain HA-free; HA access stays in adapters/controllers.
- **Event-driven state propagation:** `Dispatcher` is the runtime state source of truth; polling entities are regressions.
- **Lightweight adapter:** per-tick work is O(lights) with dict lookups, not graph walks.
- **Independent adaptation strategies:** brightness, color temperature, manual-control gating, sleep mode, room CT clamp, and device workarounds stay separated.
- **Service interception, not polling:** turn-on adaptation is injected via `light.turn_on` / `light.toggle` interception. `_async_handle_state_change` must not add a post-turn-on refresh.
- **Manual control detection:** AL contexts come from `make_al_context()` and are checked with `is_al_context(hass, context_id)`.
- **Capability detection:** missing or `None` `supported_color_modes` means on/off-only.

Pure modules today: `adaptation_engine.py`, `sun_tracker.py`, `event_resolver.py`, `daylight_control.py`, `manual_control.py`, `capability_checker.py`, `area_resolver.py`.

HA-heavy modules today: `controller.py`, `managed_light.py`, `light_adapter.py`, `interceptor.py`, `hass_utils.py`, `sensor.py`, `switch.py`.

## Configuration and Dependency Contracts

Details: [`docs/agent/config-contracts.md`](docs/agent/config-contracts.md).

- Controller config changes must preserve YAML ↔ UI schema parity.
- Config architecture is two-level: controller `ConfigEntry` plus light `ConfigSubentry`.
- Light groups selected in the add-light flow auto-split into leaf light subentries; reconfigure does not auto-split.
- Service: `adaptive_lighting_redux.set_manual_control` enables/disables manual-control locks for specific lights or all lights of given controllers.
- Runtime dependencies must already be bundled with HA (`homeassistant`, `astral`, `probatio`). Dev-only packages belong in `pyproject.toml` under `[dependency-groups] dev`.

## Dev Instance Contract

Details: [`docs/agent/dev-instance.md`](docs/agent/dev-instance.md).

- Use `scripts/setup` for environment setup.
- Use `scripts/restart-ha` to restart the HA dev instance.
- Restart HA after runtime behavior changes **only if this agent started the current instance**.
- If starting HA, immediately write the marker:

  ```bash
  bash scripts/restart-ha && echo "HA_STARTED_BY_AGENT=1" > /tmp/ha_agent_started
  ```

- Later ownership check:

  ```bash
  test -f /tmp/ha_agent_started && echo "I started HA" || echo "HA was already running"
  ```

## Docs Preview Contract

- Use `npm --prefix docs-site run dev -- --host` to start the docs dev server exposed to the host for review.
- Run it in the background so the shell stays usable:

  ```bash
  nohup npm --prefix docs-site run dev -- --host > /tmp/docs-server.log 2>&1 &
  ```

- The site is available at `http://<host>:4321/ha-adaptive-lighting-redux/`.

## Python and Typing

Details: [`docs/agent/typing.md`](docs/agent/typing.md).

- Python 3.14.2 syntax is intentional. Do not “fix” `except TypeError, ValueError:`.
- Import integration modules in tests as `custom_components.adaptive_lighting_redux`. Use the same names for mock targets.

## Concurrency Contract

Details: [`docs/agent/concurrency.md`](docs/agent/concurrency.md).

Safe APIs run callbacks on the event loop: `hass.bus.async_listen`, `async_track_state_change_event`, `async_track_time_interval`, and `async_dispatcher_connect`.

Unsafe or uncertain sync APIs such as `hass.bus.listen` and `track_state_change` require a `hass.loop.call_soon_threadsafe(...)` shim before mutating state or scheduling tasks.

## Historical Notes

Details: [`docs/agent/historical-notes.md`](docs/agent/historical-notes.md).

- Original Adaptive Lighting (`basnijholt/adaptive-lighting`) is useful for implementation research, not architecture. This rewrite follows the layered contracts above.

## Commit Style

Use conventional commits only when explicitly asked to commit.

Rules:

- lowercase subject, no trailing period
- scope when the change is limited to a subsystem, e.g. `tests`, `config-flow`, `sensor`, `sun-events`
- use `feat` and `fix` only for user-facing integration changes; describe what users can do or what now works
- use `perf` only for user-facing performance improvements, such as faster light response or fewer commands sent to devices; use `refactor`, `test`, or `ci` for internal-only speedups
- use `ci` for CI, release automation, and docs build, preview, or deployment work, including fixes (e.g. `ci: fix the docs preview URL`)
- use `docs` only for published content, structure, or user-facing docs functionality (e.g. `docs: fix broken links`); use `chore` for internal instructions or maintenance notes
- subject ≤ 72 characters
- multiple unrelated changes → multiple commits
- focus on why and user value, not mechanics

These types also apply to squash-merge PR titles. Semantic Release lists
`feat`, `fix`, and `perf` first in the changelog and puts the remaining changes under
**Other Changes**.

Automatic version bumps come from `feat` (minor), `fix` (patch), and `perf` (patch).
Reserve `!` and `BREAKING CHANGE:` for breaking `feat` or `fix` changes
(major).
