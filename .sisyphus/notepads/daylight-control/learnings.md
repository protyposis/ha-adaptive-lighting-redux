# Daylight Control — Learnings

## [2026-05-19] Session start
- Python 3.14.2 target — `except TypeError, ValueError:` is valid (unparenthesized tuple catch)
- `astral.sun.noon()` and `astral.sun.elevation()` NEVER raise at any latitude
- `astral.sun.dawn/sunrise/sunset/dusk` CAN raise ValueError/AttributeError on polar days
- `SolarEvents` at `sun_tracker.py:22-43` — `dawn`, `noon`, `dusk` stay non-Optional
- `AdaptiveValues.sun_position` stays `float` (0.0 sentinel when None)
- Approved pyright suppression at `config_flow.py:393` — DO NOT REMOVE
- 4 test files have `# pyright: reportArgumentType=false` headers — do not widen
- T13 + T14 MUST be committed together (schema-parity rule)
- No logging in per-tick hot path; once-per-day log at cache compute site is OK
- No registry walks per tick
- `daylight_control.py` should stay pure: dataclass-only module, no methods, no HA imports, no validation; `SolarEvents` remains the structural pattern reference.
- Daylight Control constants belong in `const.py` under a dedicated `# Daylight Control` block, with `CONF_` keys above matching `DEFAULT_` timedeltas
- Local QA may need `basedpyright` installed in the venv before `lsp_diagnostics` works
- Translation entries for controller options should mirror the existing `config.step.user.sections` and `options.step.init.sections` nesting, including both `data` labels and `data_description` help text.
- Daylight Control copy should mention units and the min/max pairing directly in help text, along with the default ranges.

## T6: Making sunrise/sunset Optional in SolarEvents

- Moved `sunrise` and `sunset` fields after `dusk` with `field(default=None)` — all existing call sites use keyword args so no positional breakage.
- `__post_init__` now validates `dawn≤noon≤dusk` always, then conditionally checks `dawn≤sunrise≤noon` and `noon≤sunset≤dusk` when non-None.
- `sun_position()` early-returns `1.0` when both sunrise and sunset are None (polar day), `0.0` when only one is None (degenerate case).
- `_circadian_brightness` fallback path guards `events.sunrise <= now <= events.sunset` with a None check; returns `bmax` when sunrise/sunset are both None (polar day = always bright).
- `diagnostics.py` already used `.isoformat()` directly on sunrise/sunset — guarded with `if solar_events.sunrise else None` pattern.
- `dataclasses.field` import needed alongside `dataclass` when using `field(default=None)`.
- All 561 unit tests + 79 integration tests pass after changes.

## T8 — SunTracker polar day fallback (2026-05-19)

- `sun_position(now, events: SolarEvents | None) -> float | None`: returns `None` only when `events is None`. Polar day with `sunrise=None, sunset=None` still returns `1.0` (existing behavior preserved).
- `_compute_brightness` gained `current_elevation_deg: float` param and `sun_pos: float | None` + `events: SolarEvents | None`. Binary fallback: `max_brightness` if `elevation >= 0.0` else `min_brightness`.
- `compute_from_position` now accepts `sun_pos: float | None` and `events: SolarEvents | None`; converts `None → 0.0` internally before storing in `AdaptiveValues.sun_position` (which stays `float`).
- `ControllerTick.sun_position: float` — convert `None → 0.0` at dispatch site in `_async_handle_interval`.
- All existing call sites in `controller.py` already guard `today_events is None` before calling `sun_position`, so `None` return only occurs if explicitly passed `None`.
- 4 new tests added covering: `sun_position` returns None for None events, binary fallback at positive/negative/zero elevation.

## T7 — ControllerTick extended with DaylightWindow fields

- `DaylightWindow` in `daylight_control.py` has fields: `effective_dawn`, `effective_sunrise`, `effective_sunset`, `effective_dusk` (NOT morning_start/end etc.)
- Adding optional fields with `= None` default to a frozen dataclass works cleanly — no construction sites need updating for correctness, but explicit `=None` was added for clarity
- `SunTracker.sun_position` returns `float | None` (changed in T6); the controller already had a ternary guard `sun_pos if sun_pos is not None else 0.0` to satisfy pyright
- Construction sites: `controller.py` (1), `tests/integration/test_controller.py` (1), `tests/test_dispatcher_payloads.py` (2 existing + 3 new)
- All 5 checks passed cleanly after changes

## T6 addendum: raw_sunrise/raw_sunset fields

- Added `raw_sunrise: datetime | None = None` and `raw_sunset: datetime | None = None` to `SolarEvents` after `sunset` field, alongside other Optional fields.
- No ordering validation needed for raw fields in `__post_init__` — they store pre-synthesis astral values verbatim.
- Tests confirm: stored verbatim when provided, default to None when omitted.

## T9 — Per-event solar extraction in Controller

- `_async_compute_solar_events` now extracts raw dawn/sunrise/noon/sunset/dusk and noon elevation once; only dawn/sunrise/sunset/dusk catch `ValueError`/`AttributeError` individually.
- `resolve_anchor(...)` results propagate as `None` for `SolarEvents.sunrise`/`sunset`; raw astral sunrise/sunset are kept separately in `raw_sunrise`/`raw_sunset` and are not fallback user anchors.
- Existing Daylight Control branch had two unrelated verification blockers: invalid `en.json` root structure and YAML daylight-control defaults passed as minute numbers through `cv.time_period` (interpreted as seconds). Fixed while preserving intended minute output.

## T13+T14 — Daylight Control UI + YAML + parity tests (2026-05-19)

- Storage format: total minutes as float (matching NumberSelector output). UI uses `NumberSelector` with `unit_of_measurement="min"`, min=0, max=1440 for daylight fields and max=720 for ramp fields.
- YAML schema: `vol.All(cv.time_period, lambda td: td.total_seconds() / 60, vol.Range(...))` — convert timedelta to minutes float, then range-check.
- Defaults in UI: `int(DEFAULT_*.total_seconds() // 60)` — integer minutes for clean display.
- Validators in config_flow.py: `_validate_daylight_control` checks min≤max for each pair; range constraints (max≤24h/12h) enforced by selector bounds.
- New section key `"daylight_control"` added to `_SECTION_KEYS` for `_flatten_sections`.
- Error key `"daylight_min_exceeds_max"` added to `en.json` under both `config.error` and `options.error`.
- Integration tests: `CONTROLLER_INPUT` and `_OPTIONS_SECTIONED` updated to include `daylight_control` section; 4 new integration tests added.
- All 5 checks passed: ruff check, pyright, ruff format, 582 unit tests, 83 integration tests.

## T10 — Controller DaylightWindow cache

- Controller now stores `_daylight_window_real` and `_daylight_window_user` direct attributes plus an internal `(date, options_hash)` cache key; `_async_handle_interval` passes those attributes into `ControllerTick` without recomputing.
- Daylight Control option values are read as minutes floats from UI/YAML storage and converted to `timedelta` for `DaylightLimitsConfig`; existing timedelta defaults are accepted directly.
- User DaylightWindow synthesis catches only `ValueError` at the controller cache call site, logs at WARNING once per local date, and falls back to the real window while preserving `SolarEvents.sunrise/sunset` no-raw-fallback semantics.

## T11 — Tick dispatch on polar days

- `ControllerTick.solar_events` and `ControllerTick.sun_position` are now Optional so interval ticks can represent polar/no-event days without using a `0.0` sentinel at dispatch.
- `_async_handle_interval` always dispatches after fetching sun elevation; it only calls `SunTracker.sun_position` when `solar_events`, `solar_events.sunrise`, and `solar_events.sunset` are all present.
- Daylight windows in ticks come directly from the controller cache attributes; tests cover `solar_events=None` and missing-sunrise payloads.

## T12 — Optional solar events in adaptive-value paths

- Controller now centralizes sunrise/sunset guarding in `_safe_sun_position(now, events)`, so the only direct `SunTracker.sun_position` call is behind a `events + sunrise + sunset` check.
- `async_refresh`, `async_get_current_adaptive_values`, `async_compute_adaptive_patch`, and `_async_apply_tick` all pass `sun_pos=None` through to `compute_from_position` when solar events are missing or degenerate.
- `async_compute_adaptive_patch` can now return a valid brightness patch with `solar_events=None`; color temperature still follows true sun elevation from `_async_get_sun_elevation_deg`.

## T16 — Diagnostics serialization update (2026-05-19)

- Diagnostics should treat missing `solar_events` as JSON `null`; serialize the full `SolarEvents` payload when present, including `raw_sunrise` / `raw_sunset` and other optional fields as `null` when absent.
- `daylight_window_real` and `daylight_window_user` belong at the top level of diagnostics and serialize as four ISO 8601 timestamps (`effective_dawn`, `effective_sunrise`, `effective_sunset`, `effective_dusk`).
- Integration test `test_day_rollover_recomputes_cache` needed explicit `controller.dt_util.now` patching; `_async_get_solar_events()` keys its cache off `dt_util.now(tzinfo).date()`, not the `_async_handle_interval(now)` argument.

## T17 — plot_brightness_curves script update (2026-05-19)

- `scripts/plot_brightness_curves.py` had no `resolve_anchor(...)` call site; the only API-shape update needed was `SolarEvents(raw_sunrise=..., raw_sunset=...)` at construction.
- For polar/degenerate cases, the script keeps `dawn`/`dusk` non-Optional by falling back through `dawn -> sunrise -> noon` and `dusk -> sunset -> noon`, while preserving `sunrise`/`sunset` as Optional.
- Pyright wanted the brightness-mode loop to carry the literal union type; typing the `modes` tuple as `Literal["natural", "linear", "tanh", "circadian"]` kept the script clean without suppressions.
- `python3 scripts/plot_brightness_curves.py --help`, `pyright`, `ruff check`, and LSP diagnostics all passed after the update.
