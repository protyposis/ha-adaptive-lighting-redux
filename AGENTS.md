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
config/configuration.yaml             # Pre-configured dev instance: 4 simulated lights + 2 AL controllers
docs-site/                             # USER-FACING DOCUMENTATION (Astro Starlight). Published to https://protyposis.github.io/adaptive-lighting-redux/
docs-site/src/content/docs/guides/     # User guides (setup, sleep-mode, manual-control, etc.)
docs-site/src/content/docs/reference/  # Reference docs (services.md, sensors-switches.md)
docs/                                  # Internal/developer notes (audits, research, manual QA) — NOT published
scripts/setup                          # Creates .venv + syncs deps from uv.lock (pyproject.toml)
scripts/develop                        # Launches HA dev instance against config/
scripts/restart-ha                     # Kills HA, restarts it, polls until API responds (use this always)
scripts/test-unit                      # runs unit tests
scripts/test-integration               # runs integration tests
```

**Documentation rule:** When user-visible behavior, semantics, entities, services, or configuration change — or when a non-obvious design decision needs explaining to end users — update the matching page under `docs-site/src/content/docs/`. The `docs/` directory at the repo root is for internal developer notes only; do **not** confuse the two.

## Environment Setup

```bash
# Install required system packages (reduced set from https://developers.home-assistant.io/docs/development_environment#developing-on-ubuntu--debian)
sudo apt-get update
sudo apt-get install -y build-essential python3-dev
# Setup venv and install project dependencies
scripts/setup
```

All scripts source `scripts/env` before invoking uv or HA. In a sandbox, it puts the venv at `$HOME/venv` and the uv cache at `$HOME$/uv-cache` to avoid slow mapped-directory package operations. Outside the sandbox the defaults are used. Source `scripts/env` before ad-hoc uv commands if you need the same environment.

## Definition of Done

A task is **not complete** until ALL six checks pass with zero errors:

```bash
scripts/check
```

This runs, in order:
1. Lint (`ruff check`)
2. Type check (`pyright`)
3. Format check (`ruff format --check`)
4. JSON format check (`scripts/format-json --check`)
5. Unit tests (`scripts/test-unit`)
6. Integration tests (`scripts/test-integration`)

When fixing or writing a test, run **only that test first** before running the full suite:

```bash
# Unit test (fast feedback):
scripts/test-unit -k test_name -q

# Integration test (fast feedback):
scripts/test-integration -k test_name -v
```

Only proceed to the full suite once the targeted test passes. This saves significant time on each iteration.

Run `scripts/check` before declaring work finished. Fix every error; do not suppress with `# noqa`, `# type: ignore`, or `# pyright: ignore` unless the suppression is for a known HA metaclass pattern (see below).

**Fix all test warnings.** Warnings from pytest (e.g., `@pytest.mark.asyncio` on a non-async function, deprecated fixture usage, unclosed event loops) are treated as errors. Remove incorrect decorators, update deprecated APIs, and resolve any warning emitted during `scripts/test-unit` or `scripts/test-integration` before declaring work complete.

If the HA dev instance is running, you must restart it successfully (see Dev Instance Management below).

## Code Conventions

- Follow existing patterns in the file you are editing.
- `ruff format` is the single source of truth for style — do not hand-format.
- Imports sorted by `ruff` (isort-compatible). Never add a `# noqa: I001`.
- Type annotations required on all functions and methods.
- No `Any` annotations. No `# type: ignore`. No `@ts-ignore` equivalents.
- No bare `except:` or empty `except Exception: pass`.
- Reuse code wherever possible.
- Prefer functional over classes.
- Try/except only on purpose.
- No dead code.
- Follow KISS and DRY.
- No imports in functions and methods.

## Python 3.14-Specific Syntax (DO NOT "FIX")

This project targets Python 3.14.2. Some valid 3.14 syntax looks like a bug to anyone familiar only with 3.13 or earlier. Do NOT investigate or "fix" these — they compile, run, and lint cleanly:

- **`except TypeError, ValueError:`** — In 3.14 this catches BOTH exceptions as an unparenthesized tuple (verified via `dis`: emits `BUILD_TUPLE 2` then `CHECK_EXC_MATCH`). It is NOT the Python 2 syntax and it is NOT exception-variable shadowing. Equivalent to `except (TypeError, ValueError):`. Older Python versions reject it as a SyntaxError, which is why static analysis trained on older versions flags it.

If you find yourself wondering "is this line even valid Python?" — run `.venv/bin/python -c "compile(open('FILE').read(), 'FILE', 'exec')"` ONCE and move on. Do not re-investigate.

## Performance Discipline (Lightweight Adapter)

Adaptive Lighting Redux must add **no measurable load** to Home Assistant. The integration runs alongside everything else in HA's event loop; per-tick work must stay O(lights) with cheap per-light operations.

Hard rules:

- **No registry walks per tick.** Anything that calls `entity_registry.async_get(hass).async_get(entity_id)` (or device/area equivalents) MUST be cached. Invalidate on `EVENT_ENTITY_REGISTRY_UPDATED`, `EVENT_DEVICE_REGISTRY_UPDATED`, `EVENT_AREA_REGISTRY_UPDATED` (and on relevant config changes), NEVER on every tick or every state change.
- **No room/area recomputation per tick.** Room membership and any room-derived value (e.g. CT intersection) live in a per-controller cache that is rebuilt lazily on first read after invalidation.
- **Settings changes take effect immediately.** When options or subentries change, invalidate the relevant cache AND trigger an immediate `async_refresh(on_lights, transition_override=0)` for already-on lights, identical to how `_on_controller_config_updated` already behaves. Do not wait for the next tick.
- **Per-tick work is dict lookups, not graph walks.** If a new feature needs anything more expensive per tick, design a cache and a precise invalidation contract first.

## Known Pyright Suppressions (Approved)

These two inline suppressions are intentional and must not be removed:

| Location | Suppression | Reason |
|---|---|---|
| `config_flow.py:393` | `# pyright: ignore[reportGeneralTypeIssues, reportCallIssue]` | HA `ConfigFlow(domain=DOMAIN)` uses a metaclass `__init_subclass__` pattern pyright cannot see through |

Four test files (`test_services.py`, `test_controller.py`, `test_global_interceptor.py`, `test_hass_utils.py`) carry a single-rule `# pyright: reportArgumentType=false` header. These suppress only the false positives from passing `SimpleNamespace` mocks where `HomeAssistant` (and `Controller` / `ManagedLight` / `LightAdapter`) are annotated. Each header has a multi-line justification above it explaining the specific blocker. Do not widen these headers — fix the code instead. Do not add headers to other files.

**Do not try to "fix" these headers by replacing them with `MagicMock(spec=Controller)` or inline `cast(Controller, ...)`:**

- `MagicMock(spec=Controller)` does not help. `Controller`, `ManagedLight`, and `LightAdapter` declare their public attributes inside `__init__`, not on the class body. `spec=` rejects access to instance attributes, so spec'd mocks fail at first use.
- Inline `cast(Controller, SimpleNamespace(...))` at fixture boundaries plus `cast(AsyncMock, controller.async_set_manual_control)` at every assertion site (~40 casts across the four files) trades one file-level suppression for many inline casts that erase the same type information. It does not add safety — `cast` is the type-checker equivalent of the suppression header, just spelled differently in many places.
- The real idiomatic alternative is the real `hass` fixture from `pytest-homeassistant-custom-component` plus `MockConfigEntry` for HA-owned types. That is viable, but does not eliminate the need for suppression: our own `Controller`/`ManagedLight` types still require structural fakes, and the per-test cost rises 2-3x (real `hass` adds ~70-80 ms per test). If you want to migrate for realism, do so deliberately and keep the suppression header for our-own-type fakes.

The justification comment above each header records this finding so future agents do not repeat the migration cycle.

## Integration Tests

Integration tests in `tests/integration/` run against a real in-process Home Assistant instance via `pytest-homeassistant-custom-component`. No devcontainer or running daemon required.

```bash
scripts/test-integration          # first run: ~2 min (installs homeassistant==2026.4.4)
scripts/test-integration -q       # subsequent runs: ~1 s
scripts/test-integration -k name  # filter by name
```

## Services

| Service | Description |
|---|---|
| `adaptive_lighting_redux.set_manual_control` | Enable/disable manual-control lock for specific lights or all lights of given controllers |

## Configuration Architecture

- **Level 1 — Controller** (`ConfigEntry`): global settings (temperature range, brightness range, curve, offsets, sleep mode, intervals).
- **Level 2 — Light** (`ConfigSubentry`): per-light overrides and control modes.

### Schema parity rule (YAML ↔ UI)

Any change to a controller config field must touch `config_flow.py` (UI), `__init__.py` `CONTROLLER_SCHEMA` (YAML), and `tests/test_yaml_schema.py` (rejection test) in the same commit. Reviewers must reject schema changes that touch only one of the three.

Current parity audit: [`docs/audits/schema-parity.md`](docs/audits/schema-parity.md).

### Auto-split light groups

Picking a light group entity in the add-light subentry flow (`LightSubentryFlow.async_step_user`) does not create a single subentry pointing at the group. Instead the flow:

1. Recursively expands the group to its leaf light entity ids via `expand_light_groups`.
2. Skips members that are already attached to any controller (uses `_get_all_attached_light_ids(hass)` with no exclude — cross-controller).
3. Routes to the `confirm_split` step which renders a summary of members to add and members to skip.
4. On submission, programmatically calls `hass.config_entries.async_add_subentry` once per new member and aborts with `auto_split_complete`.

If every group member is already attached, the flow aborts immediately with `auto_split_no_new_members` instead of showing the confirmation step. The reconfigure path (`async_step_reconfigure`) deliberately does not auto-split — mutating one subentry into N is not a sensible reconfigure action — and continues to surface the `light_is_group` form error.

Auto-created subentries get only `{light_entity_id, workaround=auto}` in their data dict. Per-light overrides are not bulk-applied and must be set individually via reconfigure if desired.

## Dependency Policy

No new `requirements` entries in `manifest.json`. All runtime dependencies must already be bundled with Home Assistant (`homeassistant`, `astral`, `voluptuous`). Dev-only packages go in `pyproject.toml` under `[dependency-groups] dev`.

## Dev Instance Management

**Restarting HA:**

```bash
scripts/restart-ha
```

Kills any running instance (`kill -9`), removes stale PID/lock files, starts HA via `setsid`, and polls until the API responds (up to 600 s by default; override with `HA_STARTUP_TIMEOUT`). Log is written to `logs/ha-dev.log`.

**Why `kill -9` not `pkill -f`:** `pkill -f` sends SIGTERM and waits for child processes, which can hang for minutes. `kill -9 <PID>` force-kills immediately.

**Rule:** After finishing a change that affects runtime behavior, restart HA **if and only if you started the current instance**. If HA was already running when your session began (started externally by the user), leave it untouched — the user will restart it themselves.

**Tracking whether you started HA (mandatory):**

When you start HA, immediately write a marker file so you can remember it later in the same session:

```bash
bash scripts/restart-ha && echo "HA_STARTED_BY_AGENT=1" > /tmp/ha_agent_started
```

At any point during the session, check whether you started HA:

```bash
test -f /tmp/ha_agent_started && echo "I started HA" || echo "HA was already running"
```

The file is in `/tmp/` so it is automatically cleared on reboot / new login session, which matches the lifetime of a dev HA instance.

**Log:** `logs/ha-dev.log`  
**UI:** `http://localhost:8123`

### API access

The dev instance has a pre-configured user `dev / dev`. To call the HA REST API you need a bearer token.

**Option 1 — Use the UI (simplest):**
1. Open `http://localhost:8123` and log in as `dev / dev`.
2. Go to your user profile → **Long-Lived Access Tokens**.
3. Create a token named `opencode-agent`, copy the value.
4. Save it to `/tmp/ha_agent_token` (tmpfs, auto-cleared on reboot):
   ```bash
   echo "YOUR_TOKEN_HERE" > /tmp/ha_agent_token
   ```

**Option 2 — Script it:**
If you need to create a token from the command line, use the websocket API. Install `websockets` first (`.venv/bin/pip install websockets`), then authenticate via HA's login flow and exchange the short-lived token for a long-lived one. Store the result in `/tmp/ha_agent_token`.

**Using the token:**
```bash
TOKEN=$(cat /tmp/ha_agent_token 2>/dev/null || echo "")
curl -s http://localhost:8123/api/ -H "Authorization: Bearer $TOKEN"
```

**Credentials:** `dev / dev` — baked into the dev auth store, do not commit them.

## Core Architecture Principles

Four principles the codebase upholds today. Aspirational pieces are called out explicitly — do not pretend they are enforced when they are not.

### Event-Based State Propagation

Runtime state that affects entities must be pushed through `Dispatcher` (`dispatcher.py`), not discovered by polling or ad-hoc listener lists. The dispatcher is the source of truth for controller ticks, light state changes, sleep mode, config changes, and external turn-on classification. Manual/status listener callbacks on `Controller` (`notify_manual_state_listeners`, `_manual_state_listeners`) are legacy and should be replaced rather than expanded.

- Add a dispatcher event for every new user-visible runtime state change.
- Do not mutate `hass.data` for enable/disable or manual/adaptation state without publishing a matching dispatcher event.
- Sensors, switches, and other subscribers must subscribe in `async_added_to_hass` and unregister with `async_on_remove`.
- Do not add polling entities for state already known inside the controller.

### Modular HA Boundaries

Pure computation modules must stay importable without Home Assistant. HA-facing adapters wrap them. The boundary is the line that lets us unit-test logic without `pytest-homeassistant-custom-component`. See the module breakdown under **Architecture Decisions > Layered internal architecture** below.

- Do not add HA imports to pure computation modules.
- Put registry/service/state access behind controller or adapter helpers.
- Cache derived registry results (room membership, room CT intersections); do not cache raw registry lookups unless measurement proves it helps — registry calls are already O(1) dict lookups.

### Independent Adaptation Strategies

Brightness curve, color-temperature curve, manual-control gating, sleep-mode override, room CT clamp, and device workaround are separate strategy dimensions. They are separated by modules and data objects today, but they are **not** fully pluggable — manual control in particular still spans `manual_control.py`, `managed_light.py`, `controller.py`, `interceptor.py`, and `sensor.py`. New work must improve that separation, not entrench it.

- Add new brightness behavior in the brightness strategy path, not in service interception.
- Add new color-temperature behavior in the color strategy path, not in manual-control code.
- Keep device workaround logic in `light_workarounds` / `light_adapter.py`.
- If a feature must touch controller, managed light, interceptor, and sensor at once, define the event/data boundary first and review the architecture.

### Unit And Integration Test Coverage

Pure logic gets unit tests; HA boundary behavior gets integration tests. Refactors that touch service interception, dispatcher events, registry/room caching, config updates, subentries, or runtime entity state are not complete with unit tests alone.

- Unit-test pure modules without HA fixtures (no `pytest-homeassistant-custom-component`).
- Integration-test HA service calls, entity state updates, registry interactions, and config-entry/subentry behavior under `tests/integration/`.
- Performance refactors must include a regression test for the invalidation contract they change (see `tests/test_horizon_cache_threading.py` for the pattern).
- Run the full Definition of Done before declaring completion.

### In-flight workaround cancellation

Certain light control workarounds (like IKEA Tradfri) require async sequences. When a new command arrives while a sequence is running, the old one must be cancelled immediately. This prevents race conditions and inconsistent bulb states.

The system uses a strict contract for cancellation to ensure reliability.

#### Cancellation trigger table

| Trigger | Site | Mechanism |
|---|---|---|
| Light state → OFF | `controller._async_handle_state_change` | sync `light.cancel_inflight()` |
| External manual turn_on | dispatcher subscriber on `ManualStateChanged(transition=ACTIVATED)` | sync `light.cancel_inflight()` |
| Programmatic `set_manual_control(True)` | same as above (via publish at controller.py:561) | same |
| AL supersede (new adaptation while old in-flight) | `controller.py` and `interceptor.py` workaround path | sync `cancel_inflight()` immediately followed by `hass.async_create_task` then `set_inflight_task`. No `await` between. |
| Sleep-mode toggle (per-light) | `controller.set_sleep_mode` | `await light.async_cancel_inflight()` |
| Subentry removal | `controller.async_remove_light` | sync `light.cancel_inflight()` before detach |
| Integration unload | `controller.async_unload` | `await asyncio.gather(...)` |

#### ManualTransition filter

The cancellation subscriber on `ManualStateChanged` uses a filter for `ACTIVATED` transitions. This prevents a self-denial of service loop. Without this filter, the `REFRESH` transitions sent during normal adaptation would trigger the subscriber, cancelling the very task that just started.

#### Atomicity rule

When replacing an in-flight task with a new one, you must not `await` anything between the call to `cancel_inflight()` and `set_inflight_task()`. The `async_create_task` call must happen in the same event loop tick. This guarantees that the light state holder always points to the most recent active task.

#### Identity-guarded callbacks

Any `done_callback` attached to a workaround task must verify it is still the current task for that light. Since tasks are created and replaced rapidly, a callback from an old task might fire after a new task has already taken over. Checking the task identity prevents stale callbacks from corrupting the current state.

### Future cleanup

The codebase contains a temporary wart at `controller.py:1394`. This line dispatches `ManualStateChanged` on every state change, including those from our own adaptation engine. It currently serves to trigger sensor redraws, but the name is misleading.

The planned cleanup involves moving `sensor.py:226` to subscribe to `LightStateChanged` instead. Once the sensor redraw logic depends on the state change event, the misleading dispatch at line 1394 can be removed safely.

## Architecture Decisions

### Layered internal architecture

The integration is split into pure-Python modules with no HA dependency, and thin HA adapter modules:

| Module | Role | HA dependency |
|---|---|---|
| `adaptation_engine.py` | Computes adaptive brightness/CT values from sun position | None |
| `sun_tracker.py` | Solar event math via `astral` | None |
| `event_resolver.py` | Resolves named solar events to timestamps with fallback chains | None |
| `daylight_control.py` | Daylight-window math (rise/set anchors, duration limits) | None |
| `manual_control.py` | Per-light manual override decision logic | None |
| `capability_checker.py` | Detects what a light supports from state attributes | Type-check only |
| `area_resolver.py` | Pure room-intersection logic + thin HA registry helper for entity→area resolution. Results are cached on the controller and invalidated on registry events, never recomputed per tick. | Registry-only |
| `controller.py` | Orchestrates everything; wires HA events, timers, dispatcher | Heavy |
| `managed_light.py` | Per-light state holder with capability cache and manual flags | Heavy |
| `light_adapter.py` | Issues `light.turn_on` service calls with AL context | Heavy |
| `interceptor.py` | Service-call interception for `light.turn_on`/`light.toggle` | Heavy |
| `hass_utils.py` | Service-call interception primitive | Heavy |
| `sensor.py` | Per-light adaptation status sensor entities | Heavy |
| `switch.py` | Master / per-light / sleep-mode switch entities | Heavy |

Pure modules are unit-testable without a running HA instance. Keep them free of HA imports.

### Service call interception (not polling)

Adaptive values are injected **at turn-on time** by wrapping the `light.turn_on` and `light.toggle` service handlers before HA dispatches the call. This ensures lights turn on at the correct brightness/CT immediately, without a visible two-step (turn on at default → then adapt).

Implementation: `hass_utils.setup_service_call_interceptor` replaces the registered handler with a proxy that mutates a mutable copy of `call.data` (and `call.data["params"]` when present — the HA light domain preprocesses service data into a `params` sub-key before dispatching to entity handlers). The proxy restores `call.data` as `ReadOnlyDict` before calling the original handler.

Periodic refresh (`LightController.async_apply`) handles on→on adaptation at the configured interval.

### No post-turn-on refresh

`_async_handle_state_change` does **not** schedule an immediate `async_refresh` when a light turns on. The interceptor handles that. The state-change handler's job is: update capability cache, reset manual state on off→on transitions, and trigger sensor updates.

### Manual control detection

AL-originated service calls are tracked via `make_al_context()` (`al_context.py`), which generates real ULIDs and registers them in a process-global, time-bounded tracker. Manual control is detected by calling `is_al_context(hass, context_id)` on incoming `EVENT_CALL_SERVICE` events — any `light.turn_on` whose context is **not** in the tracker is treated as a manual change. The `ManualControlTracker` records which attributes (brightness, color) were manually set. The adaptation engine respects these flags per `AdaptMode`.

Manual state is reset when a light turns off (detected in `_async_handle_state_change`), and also at the start of the interceptor for lights that are currently off.

### Capability detection

`CapabilityChecker` reads `supported_color_modes` from HA state attributes. Capabilities are cached and refreshed on every state change. `supported_color_modes` may arrive as strings (from state attributes, which are JSON-serialized) or as `ColorMode` enum objects (from entity platform objects) — the checker normalizes both to strings.

A `None` or missing `supported_color_modes` attribute is treated as on/off-only (no brightness, no color temp adaptation).

### Two-level config (Controller → Light subentries)

A `ConfigEntry` represents a controller (global adaptive settings). Each attached light is a `ConfigSubentry`. This maps cleanly to HA's UI flow and allows per-bulb overrides without separate config entries.

### Event flow (internal dispatcher)

User-visible state changes MUST push via `Dispatcher` (`dispatcher.py`). Polling and interval reads are reserved for time-driven adaptation (`ControllerTick`) only. Adding new state without a dispatcher event is a regression — sensors and other subscribers will silently go stale.

| Event | Payload | Published by | Subscribed by |
|---|---|---|---|
| `ControllerTick` | `now`, `solar_events`, `transition`, `sun_position`, `sun_elevation_deg`, `daylight_window_user` | `coordinator` interval timer | `coordinator._on_controller_tick` (drives periodic refresh) |
| `AdaptiveValuesUpdated` | `entity_id`, `adaptive_values` | `coordinator._async_handle_interval` after shared adaptive values are computed | `sensor` (controller adaptation brightness/CT sensors) |
| `LightStateChanged` | `entity_id`, `new_state`, `old_state`, `attributes` | `coordinator._async_handle_state_change` (HA state listener) | `coordinator` (manual reset on off→on, active-set update), `sensor` (redraw) |
| `ManualServiceCall` | `entity_id`, `context_id`, `has_brightness`, `has_color`, `light_was_on` | `coordinator` interceptor adapter | `coordinator` (mark manual flags) |
| `SleepModeChanged` | `entity_id`, `enabled` | `coordinator.set_sleep_mode` | `coordinator` (per-light sleep flag), `sensor` (redraw) |
| `ConfigUpdated` | `entity_id` | `coordinator.async_update_light` (after `__init__._async_sync_light_subentries` for kept subentries) | `coordinator` (immediate per-light refresh if on), `sensor` (redraw) |
| `ControllerConfigUpdated` | _(none)_ | `__init__.async_update_listener` (after subentry sync) | `coordinator` (bounce interval timer if changed), `sensor` (redraw) |
| `ControllerSuspensionChanged` | `entity_id`, `suspended` | `coordinator._enter_suspension` / `coordinator._exit_suspension` | `sensor` (status redraw) |

Subscriber lifetimes:
- `coordinator` subscribes in `async_setup` and stores unsubs in `self._dispatcher_unsubs`, drained in `async_shutdown`.
- Entities (sensor, switch) subscribe in `async_added_to_hass` and wrap each unsub in `self.async_on_remove(unsub)` to avoid listener leaks across reloads.

## Concurrency Discipline

Any state mutation or task scheduling triggered by an HA event listener (`hass.bus.async_listen`, `async_track_state_change_event`, dispatcher subscribers, service interceptors) MUST run on the event loop. If the listener is registered via the non-async variant or its execution thread is uncertain, marshal the work via `hass.loop.call_soon_threadsafe(lambda: ...)`. This applies even when the listener is declared `async def` if it was registered with a synchronous registration API.

**Off-loop state mutation from HA event callbacks — Never.**

**Safe registration APIs** (callback always runs on the event loop):
- `hass.bus.async_listen(...)`
- `async_track_state_change_event(...)`
- `async_track_time_interval(...)`
- `async_dispatcher_connect(...)`

**Unsafe registration APIs** (callback thread is the caller's thread):
- `hass.bus.listen(...)` (sync variant)
- `track_state_change(...)` (sync variant)
- Any third-party signal that does not document loop execution.

**Worked example** — if a listener registered with `hass.bus.listen` (sync) needs to mutate coordinator state:

```python
def _on_external_event(event: Event) -> None:
    def _do() -> None:
        self._cache.clear()
        self.async_schedule_refresh()

    self._hass.loop.call_soon_threadsafe(_do)

self._unsub = self._hass.bus.listen("custom_event", _on_external_event)
```

Current audit: see [`docs/audits/threading-audit.md`](docs/audits/threading-audit.md). All current listeners are registered via the safe APIs; no `call_soon_threadsafe` shim is needed today. Adding a new listener via a sync registration API requires the `_do()` + `call_soon_threadsafe` pattern.

## Commit Style

Use **semantic commits** in English:

```
type(optional-scope): short description
```

Common types: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `style`, `perf`

Examples from this repo:
- `feat: auto-select light control workaround by default`
- `fix(diagnostics): handle simulated entries and missing runtime_data`
- `feat(sun-events): add chronological event tuples for dropdown ordering`
- `fix(tests): update controller tests for AUTO workaround default`

Rules:
- Lowercase subject, no trailing period.
- Use scope in parentheses when the change is limited to a subsystem (e.g. `tests`, `config-flow`, `sensor`, `sun-events`).
- Keep subject ≤ 72 characters.
- Multiple unrelated changes → multiple commits, one per logical unit.

## Reference: Original Adaptive Lighting Repository

The original Adaptive Lighting integration ([`basnijholt/adaptive-lighting`](https://github.com/basnijholt/adaptive-lighting)) is a useful reference for **implementation approaches** — e.g. how to intercept service calls, how to read HA internals, how HA entities behave in edge cases. The issues in the repository are also valuable for product and user research.

**Do not use it as an architecture reference.** This rewrite exists precisely because the original AL's architecture (monolithic coordinator, heavy global state, no separation of concerns) was the problem. When researching how something works in HA, consult the original AL source. When deciding how to structure this integration, follow the layered architecture above.
