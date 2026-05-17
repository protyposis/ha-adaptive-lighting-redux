# Threading & Concurrency Audit

Tracks every Home Assistant event subscriber, state listener, time-interval callback, and shutdown registration in `custom_components/adaptive_lighting_redux/` against the rule:

> Any state mutation or task scheduling triggered by an HA event listener (`hass.bus.async_listen`, `async_track_state_change_event`, dispatcher subscribers, service interceptors) MUST run on the event loop. If the listener is registered via the non-async variant or its execution thread is uncertain, marshal the work via `hass.loop.call_soon_threadsafe(lambda: ...)`. This applies even when the listener is declared `async def` if it was registered with a synchronous registration API.

## Registration sites

| File | Line | Registration API | Listener | Loop-safe? | Notes |
|---|---|---|---|---|---|
| `horizon_cache.py` | 38 | `hass.bus.async_listen` | `_async_handle_core_config_update` | SAFE | `async_listen` dispatches callbacks on the event loop. Body only clears dicts; no scheduling. |
| `group_expansion.py` | 51 | `bus.async_listen` | `_on_registry_updated` | SAFE | `async_listen` loop-safe. Mutates module-level cache dict. |
| `interceptor.py` | 110 | `hass.bus.async_listen(EVENT_CALL_SERVICE, ...)` | `_on_event` | SAFE | Loop-safe registration. Body dispatches `ManualServiceCall` via dispatcher (loop-safe). |
| `repairs.py` | 86 | `hass.bus.async_listen` | `_on_registry_updated` | SAFE | Loop-safe registration. Body schedules `hass.async_create_task` (loop-safe). |
| `controller.py` | 181 | `hass.bus.async_listen(EVENT_ENTITY_REGISTRY_UPDATED, ...)` | `_on_registry_updated` | SAFE | Loop-safe registration. Invalidates area-resolver cache. |
| `controller.py` | 184 | `hass.bus.async_listen(EVENT_DEVICE_REGISTRY_UPDATED, ...)` | `_on_registry_updated` | SAFE | Same. |
| `controller.py` | 187 | `hass.bus.async_listen(EVENT_AREA_REGISTRY_UPDATED, ...)` | `_on_registry_updated` | SAFE | Same. |
| `controller.py` | 304 | `async_track_state_change_event` | `_async_handle_state_change` | SAFE | Helper schedules on event loop. |
| `controller.py` | 613 | `async_track_time_interval` | `_on_controller_tick` | SAFE | Time-interval callbacks run on the event loop. |
| `controller.py` | 226 | (call site, not a registration) | `self.hass.loop.call_soon_threadsafe(listener)` | REFERENCE PATTERN | Defensive — manual-state listeners may have been registered from arbitrary threads (entity `async_added_to_hass` is loop-thread but the listener contract is broader). |
| `__init__.py` | 231 | `async_track_state_change_event` | `_on_state_change` | SAFE | Loop-safe helper. |
| `device_helpers.py` | 45 | `async_track_state_change_event` | `_on_light_state` | SAFE | Loop-safe helper. |
| `device_helpers.py` | 74 | `async_track_state_change_event` | `_on_light_state` | SAFE | Loop-safe helper. |

## Conclusion

**Zero UNSAFE sites.** All HA event subscribers are registered via async-variant APIs (`bus.async_listen`, `async_track_state_change_event`, `async_track_time_interval`), which guarantee callback execution on the HA event loop. State mutation inside the callbacks is therefore not racy.

The pre-attempt-2 hardening plan called out `horizon_cache.py:48-50` as UNSAFE. Verified false — `bus.async_listen` is the loop-safe variant. The handler clears `self._cache` and `self._unavailable` on `EVENT_CORE_CONFIG_UPDATE`, both running on the event loop with no preemption.

## Regression guard

Even though no code fix is required, a unit test (`tests/test_horizon_cache_threading.py`) asserts that `_async_handle_core_config_update` clears the in-memory cache when fired from the event loop, locking in the invariant for future refactors.

## Concurrency rule (codified)

The verbatim rule above is now in `AGENTS.md` → "Concurrency Discipline" with a worked `call_soon_threadsafe` example for the (currently hypothetical) case of a synchronously-registered listener.
