# Agent Concurrency Contract

Use this when adding or changing Home Assistant event listeners, dispatcher subscribers, service interceptors, timers, or task scheduling.

## Rule

Any state mutation or task scheduling triggered by an HA event listener must run on the event loop.

This applies to callbacks registered through:

- `hass.bus.async_listen`
- `async_track_state_change_event`
- dispatcher subscribers
- service interceptors

If the listener is registered via a non-async variant or its execution thread is uncertain, marshal work via `hass.loop.call_soon_threadsafe(lambda: ...)`. This applies even when the listener is declared `async def` if registration used a synchronous API.

**Off-loop state mutation from HA event callbacks is never allowed.**

## Safe registration APIs

These callbacks always run on the event loop:

- `hass.bus.async_listen(...)`
- `async_track_state_change_event(...)`
- `async_track_time_interval(...)`
- `async_dispatcher_connect(...)`

## Unsafe registration APIs

These callbacks run on the caller's thread or do not document loop execution:

- `hass.bus.listen(...)` sync variant
- `track_state_change(...)` sync variant
- any third-party signal without documented loop execution

## Shim pattern

If a listener registered with `hass.bus.listen` needs to mutate coordinator state:

```python
def _on_external_event(event: Event) -> None:
    def _do() -> None:
        self._cache.clear()
        self.async_schedule_refresh()

    self._hass.loop.call_soon_threadsafe(_do)

self._unsub = self._hass.bus.listen("custom_event", _on_external_event)
```

Current audit: [`../audits/threading-audit.md`](../audits/threading-audit.md). All current listeners are registered via safe APIs; no `call_soon_threadsafe` shim is needed today. Adding a listener through a sync registration API requires the `_do()` + `call_soon_threadsafe` pattern.
