# YAML ↔ UI Schema Parity Audit

Compares every controller-level `CONF_*` accepted by `custom_components/adaptive_lighting_redux/config_flow.py` (UI) against `_CONTROLLER_YAML_SCHEMA` in `custom_components/adaptive_lighting_redux/__init__.py` (YAML import).

A field that is accepted in one path but not the other is a **drift** — it silently disappears or is silently rejected depending on which entry path the user picks. The hardening goal is **strict parity** with identical validators (range, type, enum membership) on both sides.

## Controller-level fields

| Field | UI selector | UI validation | YAML validator | Status |
|---|---|---|---|---|
| `CONF_CONTROLLER_NAME` | `TextSelector` | non-empty | `cv.string` (required) | OK |
| `CONF_ADAPT_MODE` | `SelectSelector(AdaptMode)` | enum | `vol.In(AdaptMode)` | OK |
| `CONF_ROOM_COLOR_NORMALIZATION` | `BooleanSelector` | bool | **MISSING** | DRIFT |
| `CONF_MIN_COLOR_TEMP` | `NumberSelector(1000..10000)` | range | `vol.Range(1000, 10000)` | OK |
| `CONF_MAX_COLOR_TEMP` | `NumberSelector(1000..10000)` | range | `vol.Range(1000, 10000)` | OK |
| `CONF_MIN_BRIGHTNESS` | `NumberSelector(1..100)` | range | `vol.Range(1, 100)` | OK |
| `CONF_MAX_BRIGHTNESS` | `NumberSelector(1..100)` | range | `vol.Range(1, 100)` | OK |
| `CONF_BRIGHTNESS_MODE` | `SelectSelector(BrightnessMode)` | enum | `vol.In(BrightnessMode)` | OK |
| `CONF_SUNRISE_EVENT` | `SelectSelector(MORNING_EVENTS_CHRONOLOGICAL)` | enum | **MISSING** | DRIFT |
| `CONF_SUNSET_EVENT` | `SelectSelector(EVENING_EVENTS_CHRONOLOGICAL)` | enum | **MISSING** | DRIFT |
| `CONF_SUNRISE_OFFSET_MINUTES` | `NumberSelector(-180..180)` | range | `vol.Range(OFFSET_MIN_MINUTES, OFFSET_MAX_MINUTES)` | OK |
| `CONF_SUNSET_OFFSET_MINUTES` | `NumberSelector(-180..180)` | range | `vol.Range(OFFSET_MIN_MINUTES, OFFSET_MAX_MINUTES)` | OK |
| `CONF_EARLIEST_SUNRISE` | `TimeSelector` | `HH:MM[:SS]` | `cv.string` | DRIFT (weak validator) |
| `CONF_LATEST_SUNRISE` | `TimeSelector` | `HH:MM[:SS]` | **MISSING** | DRIFT |
| `CONF_EARLIEST_SUNSET` | `TimeSelector` | `HH:MM[:SS]` | **MISSING** | DRIFT |
| `CONF_LATEST_SUNSET` | `TimeSelector` | `HH:MM[:SS]` | `cv.string` | DRIFT (weak validator) |
| `CONF_SLEEP_COLOR_TEMP` | `NumberSelector(500..5000)` | range | `vol.Range(500, 5000)` | OK |
| `CONF_SLEEP_BRIGHTNESS` | `NumberSelector(1..100)` | range | `vol.Range(1, 100)` | OK |
| `CONF_TRANSITION` | `NumberSelector(0..300)` | range | `vol.Range(0, 300)` | OK |
| `CONF_SLEEP_TRANSITION` | `NumberSelector(0..300)` | range | `vol.Range(0, 300)` | OK |
| `CONF_INTERVAL` | `NumberSelector(10..3600)` | range | `vol.Range(10, 3600)` | OK |
| `CONF_WAKE_TIME` | `daily_cycle` / `TimeSelector` | `cv.time` | `cv.time` | OK |
| `CONF_SLEEP_TIME` | `daily_cycle` / `TimeSelector` | `cv.time` | `cv.time` | OK |

The controller form now groups these fields under `daily_cycle`, and `_SECTION_KEYS` was expanded to `{"general", "daily_cycle", "sleep", "timing", "overrides"}` to match the new section layout.

`auto_sleep_mode` is intentionally service-only: it is not exposed in `config_flow.py` or `_CONTROLLER_YAML_SCHEMA`, and it stays out of YAML import on purpose.

## Per-light subentry fields (`_LIGHT_YAML_SCHEMA` vs add/reconfigure light flow)

| Field | UI selector | YAML validator | Status |
|---|---|---|---|
| `CONF_LIGHT_ENTITY_ID` | `EntitySelector(domain=light)` | `cv.entity_id` | OK |
| `CONF_WORKAROUND` | `SelectSelector(WorkaroundType)` | `vol.In(WorkaroundType)` | OK |
| `CONF_OVERRIDE_MIN_COLOR_TEMP` | `NumberSelector(1000..10000)` | `vol.Range(1000, 10000)` | OK |
| `CONF_OVERRIDE_MAX_COLOR_TEMP` | `NumberSelector(1000..10000)` | `vol.Range(1000, 10000)` | OK |
| `CONF_OVERRIDE_MIN_BRIGHTNESS` | `NumberSelector(1..100)` | `vol.Range(1, 100)` | OK |
| `CONF_OVERRIDE_MAX_BRIGHTNESS` | `NumberSelector(1..100)` | `vol.Range(1, 100)` | OK |
| `CONF_OVERRIDE_ADAPT_MODE` | `SelectSelector(AdaptMode)` | `vol.In(AdaptMode)` | OK |

All per-light fields are at parity.

## Drift summary

Six controller-level fields drift:

1. `CONF_ROOM_COLOR_NORMALIZATION` — UI-only (boolean toggle, defaults `False`).
2. `CONF_SUNRISE_EVENT` — UI-only (enum dropdown of 9 morning anchors).
3. `CONF_SUNSET_EVENT` — UI-only (enum dropdown of 9 evening anchors).
4. `CONF_LATEST_SUNRISE` — UI-only (`TimeSelector`).
5. `CONF_EARLIEST_SUNSET` — UI-only (`TimeSelector`).
6. `CONF_EARLIEST_SUNRISE` / `CONF_LATEST_SUNSET` — present but weakly validated as `cv.string` rather than `cv.time`.

Effect today: a YAML user picking a chronological sun anchor or enabling room CT normalization gets `vol.MultipleInvalid: extra keys not allowed`. A YAML user supplying `earliest_sunrise: "not-a-time"` gets accepted at import, then crashes deep inside `sun_tracker` at parse time.

## Fix plan

Two logical commits:

1. **Time fields** — add `CONF_LATEST_SUNRISE` and `CONF_EARLIEST_SUNSET` to YAML schema; upgrade all four time keys from `cv.string` to `cv.time` (validates `HH:MM[:SS]` at import).
2. **Anchor + room-CT fields** — add `CONF_SUNRISE_EVENT`, `CONF_SUNSET_EVENT` (each with `vol.In([e.value for e in SunEventId])`) and `CONF_ROOM_COLOR_NORMALIZATION` (`cv.boolean`, default `DEFAULT_ROOM_COLOR_NORMALIZATION`) to YAML schema.

Each commit includes the corresponding rejection test in `tests/test_yaml_schema.py` that asserts:

- The new key is accepted with a valid value.
- The new key is rejected (raises `vol.Invalid` / `vol.MultipleInvalid`) with an invalid value.
- (For enums) Invalid enum members are rejected with a descriptive message.

## Parity rule (codified)

The invariant goes into `AGENTS.md` → "Configuration Architecture":

> Any change to a controller config field must touch `config_flow.py` (UI), `__init__.py` `CONTROLLER_SCHEMA` (YAML), and `tests/test_yaml_schema.py` (rejection test) in the same commit. Reviewers must reject schema changes that touch only one of the three.
