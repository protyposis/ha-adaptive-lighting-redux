# Agent Architecture Contracts

Use this when changing runtime behavior, Home Assistant boundaries, adaptation logic, services, entities, or performance-sensitive paths.

## Core anchors

- **Event-driven state propagation:** user-visible runtime state changes publish through `Dispatcher`.
- **Layered HA boundary:** pure computation modules stay importable without Home Assistant.
- **Lightweight adapter:** per-tick work stays O(lights) with cheap per-light operations.
- **Independent adaptation strategies:** brightness, color temperature, manual control, sleep mode, room clamp, and device workarounds stay separated.
- **Adaptation clock:** refreshes, turn-on, and periodic evaluation use the controller's injected UTC clock. Home Assistant timers and device transition deadlines still use wall-clock time. Tests that only need to choose an adaptation time can pass a callable as `adaptation_clock`.
- **Preview parity:** preview changes the time used to evaluate adaptation. At the same date and time, with the same settings and light state, preview and live adaptation must produce the same brightness and color targets for each light. Use the same code for per-light overrides, sleep settings, manual-control rules, and room and device limits. When changing how targets are calculated, verify parity in Home Assistant integration tests.
- **Preview frames:** the action samples one playback clock and passes the simulated time to each participating controller. Each controller shares one on-demand curve sample per frame between ticks, refresh, and turn-on, then applies each light's constraints. Ticks apply only the current frame. An in-progress turn-on can finish its frame while playback advances, but replacement or expiry invalidates its sample. Controller-wide `AdaptiveValuesUpdated` events still report live adaptation.
- **Preview solar geometry:** compute each date when first sampled. One preview-local lock serializes misses for geometry and frame samples; completed results are reused. Solar refreshes invalidate the results, and clearing the preview drops them.

## Performance discipline

Adaptive Lighting Redux must add **no measurable load** to Home Assistant. The integration runs alongside everything else in HA's event loop; per-tick work must stay O(lights) with cheap per-light operations.

Hard rules:

- **No registry walks per tick.** Anything that calls `entity_registry.async_get(hass).async_get(entity_id)` or device/area equivalents must be cached. Invalidate on `EVENT_ENTITY_REGISTRY_UPDATED`, `EVENT_DEVICE_REGISTRY_UPDATED`, `EVENT_AREA_REGISTRY_UPDATED`, and relevant config changes — never on every tick or state change.
- **No room/area recomputation per tick.** Room membership and room-derived values, such as CT intersection, live in a per-controller cache rebuilt lazily after invalidation.
- **Settings changes take effect immediately.** When options or subentries change, invalidate the relevant cache and trigger `async_refresh(on_lights, transition_override=0)` for already-on lights, matching `_on_controller_config_updated` behavior.
- **Per-tick work is dict lookups, not graph walks.** If a feature needs more expensive per-tick work, design a cache and precise invalidation contract first.

## Event-based state propagation

Runtime state that affects entities must be pushed through `Dispatcher` (`dispatcher.py`), not discovered by polling or ad-hoc listener lists. Dispatcher is the source of truth for controller ticks, light state changes, sleep mode, config changes, and external turn-on classification.

Manual/status listener callbacks on `Controller` (`notify_manual_state_listeners`, `_manual_state_listeners`) are legacy and should be replaced rather than expanded.

Rules:

- Add a dispatcher event for every new user-visible runtime state change.
- Do not mutate `hass.data` for enable/disable or manual/adaptation state without publishing a matching dispatcher event.
- Sensors, switches, and other subscribers subscribe in `async_added_to_hass` and unregister with `async_on_remove`.
- Do not add polling entities for state already known inside the controller.

### Event flow

| Event | Payload | Published by | Subscribed by |
|---|---|---|---|
| `ControllerTick` | `now` (wall time), `adaptation_time`, `adaptive_values`, `transition`, optional `preview_frame` and `sleep_mode_override` | Controller's normal interval or preview timer | `controller._on_controller_tick` |
| `AdaptiveValuesUpdated` | `entity_id`, `adaptive_values` | `coordinator._async_handle_interval` | `sensor` |
| `LightStateChanged` | `entity_id`, `new_state`, `old_state`, `attributes` | `coordinator._async_handle_state_change` | `coordinator`, `sensor` |
| `ManualServiceCall` | `entity_id`, `context_id`, `has_brightness`, `has_color`, `light_was_on` | `coordinator` interceptor adapter | `coordinator` |
| `SleepModeChanged` | `entity_id`, `enabled` | `coordinator.set_sleep_mode` | `coordinator`, `sensor` |
| `ConfigUpdated` | `entity_id` | `coordinator.async_update_light` | `coordinator`, `sensor` |
| `ControllerConfigUpdated` | none | `__init__.async_update_listener` | `coordinator`, `sensor` |
| `ControllerSuspensionChanged` | `entity_id`, `suspended` | `coordinator._enter_suspension` / `coordinator._exit_suspension` | `sensor` |

Subscriber lifetimes:

- `coordinator` subscribes in `async_setup` and stores unsubs in `self._dispatcher_unsubs`, drained in `async_shutdown`.
- Entities (`sensor`, `switch`) subscribe in `async_added_to_hass` and wrap each unsub in `self.async_on_remove(unsub)`.

## Layered internal architecture

Pure computation modules must stay importable without Home Assistant. HA-facing adapters wrap them. This boundary lets unit tests exercise logic without loading Home Assistant's pytest plugin.

| Module | Role | HA dependency |
|---|---|---|
| `adaptation_engine.py` | Computes adaptive brightness/CT values from sun position | None |
| `sun_tracker.py` | Solar event math via `astral` | None |
| `event_resolver.py` | Resolves named solar events to timestamps with fallback chains | None |
| `daylight_control.py` | Daylight-window math | None |
| `manual_control.py` | Per-light manual override decision logic | None |
| `capability_checker.py` | Detects light support from state attributes | Type-check only |
| `area_resolver.py` | Pure room-intersection logic + thin registry helper | Registry-only |
| `controller.py` | Orchestrates HA events, timers, dispatcher | Heavy |
| `managed_light.py` | Per-light state holder | Heavy |
| `light_adapter.py` | Issues `light.turn_on` calls with AL context | Heavy |
| `interceptor.py` | Intercepts `light.turn_on`/`light.toggle` | Heavy |
| `hass_utils.py` | Service-call interception primitive | Heavy |
| `sensor.py` | Per-light adaptation status sensors | Heavy |
| `switch.py` | Master, per-light, sleep-mode switches | Heavy |

Rules:

- Do not add HA imports to pure computation modules.
- Put registry/service/state access behind controller or adapter helpers.
- Cache derived registry results such as room membership and room CT intersections. Do not cache raw registry lookups unless measurement proves it helps; registry calls are already O(1) dict lookups.

## Independent adaptation strategies

Brightness curve, color-temperature curve, manual-control gating, sleep-mode override, room CT clamp, and device workaround are separate strategy dimensions. They are separated by modules and data objects today, but are not fully pluggable; manual control still spans `manual_control.py`, `managed_light.py`, `controller.py`, `interceptor.py`, and `sensor.py`.

Rules:

- Add brightness behavior in the brightness strategy path, not in service interception.
- Keep each action handler and its schema in its own module under `services/`. The package registers the actions and shares controller lookup and target resolution.
- Add color-temperature behavior in the color strategy path, not in manual-control code.
- Keep device workaround logic in `light_workarounds` / `light_adapter.py`.
- If a feature must touch controller, managed light, interceptor, and sensor at once, define the event/data boundary first and review the architecture.

## Service call interception, not polling

Adaptive values are injected **at turn-on time** by wrapping `light.turn_on` and `light.toggle` service handlers before HA dispatches the call. This prevents a visible two-step of turning on at default values then adapting.

`hass_utils.setup_service_call_interceptor` replaces the registered handler with a proxy that mutates a mutable copy of `call.data` and `call.data["params"]` when present. HA light preprocessing may place service data under `params`. The proxy restores `call.data` as `ReadOnlyDict` before calling the original handler.

Periodic refresh (`LightController.async_apply`) handles on→on adaptation at the configured interval.

`_async_handle_state_change` does **not** schedule an immediate `async_refresh` when a light turns on. The interceptor handles that. The state-change handler updates capability cache, resets manual state on off→on transitions, and triggers sensor updates.

## Manual control detection

AL-originated service calls are tracked via `make_al_context()` (`al_context.py`), which generates real ULIDs and registers them in a process-global, time-bounded tracker.

Manual control is detected by `is_al_context(hass, context_id)` on incoming `EVENT_CALL_SERVICE` events. Any `light.turn_on` whose context is **not** in the tracker is treated as a manual change. `ManualControlTracker` records which attributes — brightness and color — were manually set. The adaptation engine respects those flags per `AdaptMode`.

Manual state resets when a light turns off in `_async_handle_state_change`, and at the start of the interceptor for lights that are currently off.

## Capability detection

`CapabilityChecker` reads `supported_color_modes` from HA state attributes. Capabilities are cached and refreshed on every state change.

`supported_color_modes` may arrive as strings from serialized state attributes or as `ColorMode` enum objects from entity platform objects; the checker normalizes both to strings.

Missing or `None` `supported_color_modes` means on/off-only: no brightness or color temperature adaptation.

## In-flight workaround cancellation contract

Certain light control workarounds, such as IKEA Tradfri, require async sequences. When a new command arrives while a sequence is running, the old one must be cancelled immediately.

### Cancellation triggers

| Trigger | Site | Mechanism |
|---|---|---|
| Light state → OFF | `controller._async_handle_state_change` | sync `light.cancel_inflight()` |
| External manual turn_on | dispatcher subscriber on `ManualStateChanged(transition=ACTIVATED)` | sync `light.cancel_inflight()` |
| Programmatic `set_manual_control(True)` | same as above, via publish at `controller.py:561` | same |
| AL supersede | `controller.py` and `interceptor.py` workaround path | sync `cancel_inflight()` immediately followed by `hass.async_create_task` then `set_inflight_task`; no `await` between |
| Sleep-mode toggle, per-light | `controller.set_sleep_mode` | `await light.async_cancel_inflight()` |
| Subentry removal | `controller.async_remove_light` | sync `light.cancel_inflight()` before detach |
| Integration unload | `controller.async_unload` | `await asyncio.gather(...)` |

### Required safeguards

- The cancellation subscriber on `ManualStateChanged` filters for `ACTIVATED`. Do not cancel on `REFRESH`; that would cancel normal adaptation tasks.
- When replacing an in-flight task, do not `await` between `cancel_inflight()` and `set_inflight_task()`. Create and register the new task in the same event loop tick.
- Any `done_callback` on a workaround task must verify it is still the current task for that light before mutating state.
