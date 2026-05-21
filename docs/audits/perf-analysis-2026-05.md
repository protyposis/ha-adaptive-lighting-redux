# Performance Audit — 2026-05

_Last reviewed: 2026-05-21. Revisit if `controller.py`, `dispatcher.py`, `capability_checker.py`, `area_resolver.py`, or `hass_utils.py` change substantially._

Snapshot of `custom_components/adaptive_lighting_redux/` under the scenario the integration is built for: multiple controllers, many attached lights, frequent ticks, frequent `light.turn_on`/`light.toggle` calls, frequent state-change bursts.

Tested against the AGENTS.md "Performance Discipline" contract:

> Per-tick work stays O(lights) with cheap per-light operations. No registry walks per tick. No room/area recomputation per tick. Settings changes take effect immediately. Per-tick work is dict lookups, not graph walks.

## Hot paths (worst → best)

### H1 — Room-clamp cache invalidated on every managed-light state change (REGRESSION)

`controller.py:972` calls `self._invalidate_room_clamp_cache()` from `_async_handle_state_change` for every managed-light state event. The room-clamp cache is rebuilt on the next read after every brightness pulse, every `last_updated` bump, every restoration-pending flicker. Direct violation of:

> No room recomputation per tick. Room membership and any room-derived value (e.g. CT intersection) live in a per-controller cache that is rebuilt lazily on first read after invalidation.

Invalidation contract should be:
- `EVENT_ENTITY_REGISTRY_UPDATED`, `EVENT_DEVICE_REGISTRY_UPDATED`, `EVENT_AREA_REGISTRY_UPDATED` (already wired).
- Subentry add / remove / reconfigure (controller config change).
- Capability-affecting attribute changes on a managed light (`supported_color_modes`, `min_color_temp_kelvin`, `max_color_temp_kelvin`). Brightness or generic attribute churn must NOT invalidate.

Severity: **HIGH**. Fix is small and surgical; needs a capability-signature compare in `capability_checker.py` / `managed_light.py` so the controller can decide whether to invalidate.

### H2 — Service interceptor copies `call.data` and `call.data["params"]` unconditionally

`hass_utils.py:80-90` and the wrapper in `interceptor.py` allocate a shallow copy of the service data (and the `params` sub-dict) on **every** `light.turn_on` and `light.toggle` in HA, including for lights this integration does not manage.

Severity: **LOW-MEDIUM**. Two small allocations per call; not in the AL tick loop. Fast-path early-out (no managed entity_id intersection → return original handler with no copy) would eliminate the cost for non-AL traffic, which is the majority on most HA installs.

Risk: subtle. The dispatcher contract for `light.turn_on` already preprocesses `data` into `params`; an early-out must not break that preprocessing. Touch only after the cheaper cleanup waves land.

### H3 — `ALSleepModeSwitch.is_on` scans all managed lights

`switch.py:198-231` walks every managed light per `is_on` read to decide whether sleep mode is "on" for the controller. HA reads `is_on` on every state update of the entity and during recorder writes.

Severity: **LOW**. O(lights), but the lists are small and reads are infrequent. Replace with a counter on the controller (`_sleep_mode_count`) maintained on `SleepModeChanged`; switch reads O(1). Only worth doing alongside the Wave 2 dispatcher cleanup, not on its own.

### H4 — Repeated `entry.options.get(...)` and `CurveConfig` rebuilds per tick

`controller.py:263-265, 405-406, 673-694, 720-781, 877-901, 927-952` each pull individual options out of `entry.options` (cheap dict lookups) and reconstruct a `CurveConfig` from those options inside per-light loops. Dict lookups are fast, but doing 6-12 of them per light per tick plus a dataclass build is wasted work the cache invariant could absorb.

Severity: **LOW**. Take a single `RuntimeOptions` snapshot at the start of each tick and reuse it for every light. Invalidate on `ConfigUpdated` / `ControllerConfigUpdated`, which already exist.

### H5 — Duplicate `dict(attributes)` copies in state-change handler

`controller.py:967-991` builds `dict(attributes)` for the `LightStateChanged` dispatcher payload AND a second `dict(attributes)` for the `ExternalTurnOnDetected` path when applicable. The `LightStateChanged` payload fields (`new_state`, `old_state`, `attributes`) are unread by every subscriber checked.

Severity: **LOW**. Drop unread fields (see Wave 2 dead-payload cleanup) and the second copy disappears. Pure subtraction.

### H6 — `CapabilityChecker._cache` is dead weight

`capability_checker.py:123-159` maintains an internal `_cache` dict, but `ManagedLight` constructs a throwaway `CapabilityChecker()` for every call, so the cache never persists. The real cache lives on `ManagedLight._capabilities`. Making `CapabilityChecker` stateless removes confusing dead state and matches the actual call pattern.

Severity: **NONE for perf**, **LOW for clarity**. Bundle with H1 since both touch capability handling.

## Cold-path notes (verified clean)

- All HA event subscriptions in `controller.py:181-304`, `__init__.py:231`, `device_helpers.py:45,74`, `horizon_cache.py:38`, `group_expansion.py:51`, `interceptor.py:110`, `repairs.py:86` use the async/loop-safe registration APIs. No threading hazards. See `threading-audit.md`.
- Per-tick solar math (`sun_tracker.py`, `event_resolver.py`, `daylight_control.py`) is O(lights) and pure-Python with no allocations beyond the curve evaluation. Commit `e18a249` already removed the previous O(lights × events) regression; no further optimisation needed here.
- Astral horizon lookups go through `horizon_cache.py` and only repopulate on `EVENT_CORE_CONFIG_UPDATE`.

## Recommended fix order

1. **H1** — invalidation-contract fix for the room-clamp cache (regression, biggest win).
2. **H5** — drop unread dispatcher payload fields, collapse the double `dict(attributes)`.
3. **H4** — `RuntimeOptions` snapshot per tick.
4. **H6** — stateless `CapabilityChecker`.
5. **H3** — aggregate sleep-mode counter.
6. **H2** — interceptor fast-path (most risk, smallest gain; do last).

No `DataUpdateCoordinator` migration. The `Controller` owns service interception, per-light mutable state, subentry lifecycle, and immediate config-update refresh. None of that fits the `DataUpdateCoordinator` model, which is shaped for shared periodic data fetching. Borrow `async_track_state_change_event` (already used) and possibly a narrowly-configured `Debouncer` only if a future feature genuinely needs burst coalescing — current options-save flow needs immediate apply, not debounce.

## Out of scope (intentionally not done here)

- HA-native pattern realignment (`DataUpdateCoordinator`, central `Debouncer`) — see above.
- Strategy-pluggability rework for manual control — coupling is real but architectural, not a perf hot path.
- `area_resolver.py` purity reclassification — documentation fix, lands with the AGENTS.md update.
