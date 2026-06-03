# Upstream Feature Tracking

Compiled from all **185 open issues** in [basnijholt/adaptive-lighting](https://github.com/basnijholt/adaptive-lighting) as of 2026-04-27.

Issues are **grouped by similarity** — multiple separate issues requesting the same capability are merged into a single cluster. Ranking is by **combined engagement** (💬 comments + 👍 reactions) across all issues in the cluster, which better reflects true demand than any single issue's count alone.

## Ranking Methodology

Each cluster's score = Σ comments + Σ 👍 reactions across all member issues.  
"# issues" = number of distinct issues requesting the same capability.  
Regression/bug clusters are listed separately at the bottom — they reflect maintenance burden, not feature demand.

---

## Feature Request Clusters

### 1. Manual Control Detection & Take-Over Reliability
**Score: 154** (💬112 + 👍42) · **14 issues**: [#954](https://github.com/basnijholt/adaptive-lighting/issues/954) [#1070](https://github.com/basnijholt/adaptive-lighting/issues/1070) [#889](https://github.com/basnijholt/adaptive-lighting/issues/889) [#435](https://github.com/basnijholt/adaptive-lighting/issues/435) [#451](https://github.com/basnijholt/adaptive-lighting/issues/451) [#945](https://github.com/basnijholt/adaptive-lighting/issues/945) [#730](https://github.com/basnijholt/adaptive-lighting/issues/730) [#802](https://github.com/basnijholt/adaptive-lighting/issues/802) [#1060](https://github.com/basnijholt/adaptive-lighting/issues/1060) [#1051](https://github.com/basnijholt/adaptive-lighting/issues/1051) [#918](https://github.com/basnijholt/adaptive-lighting/issues/918) [#290](https://github.com/basnijholt/adaptive-lighting/issues/290) [#1193](https://github.com/basnijholt/adaptive-lighting/issues/1193) [#1187](https://github.com/basnijholt/adaptive-lighting/issues/1187)

The single most active theme. Sub-requests within this cluster:

- **Take-over stops working after HA updates** (#954, #1070) — the most-commented individual issues; `take_over_control` detection breaks on HA internals changes.
- **Brightness-only manual control** (#889, #290) — users want to manually set brightness and have AL continue adapting color temp, without locking both. ✅ *Already implemented via `adapt_unspecified` + per-attribute `ManualState`. Needs documentation.*
- **Manual control not detected via external apps** (#435, #1193) — Philips Hue app, LIFX app, and other non-HA interfaces bypass the service bus entirely; AL does not see these changes.
- **Groups not marked manual** (#945) — turning on a group member individually does not mark the group's AL instance as manually controlled.
- **Manual state reset options** (#1051, #918) — users want `manual_control` to either persist across off→on, or expire after N seconds.

**Implementation notes:**
- External-app detection (#435, #1193) requires polling state after a debounce window or using `detect_non_ha_changes`. Architecturally expensive — defer.
- Brightness-only take-over: already implemented. Add README section.
- Persistent manual state across off→on: add `CONF_KEEP_MANUAL_CONTROL_ON_TURN_OFF` boolean to controller config; in `_async_handle_state_change` skip `reset_manual()` on turn-off when flag is set.
- Timed expiry: add `CONF_MANUAL_CONTROL_RESET_AFTER` (int, 0 = disabled); schedule a one-shot `async_call_later` on manual set.

**Status:** ⬜ Partially implemented — external app detection deferred; persistence and timed-expiry flags pending

---

### 2. Color Temperature Curve Shape & Customisation
**Score: 93** (💬47 + 👍46) · **8 issues**: [#62](https://github.com/basnijholt/adaptive-lighting/issues/62) [#892](https://github.com/basnijholt/adaptive-lighting/issues/892) [#989](https://github.com/basnijholt/adaptive-lighting/issues/989) [#795](https://github.com/basnijholt/adaptive-lighting/issues/795) [#813](https://github.com/basnijholt/adaptive-lighting/issues/813) [#1007](https://github.com/basnijholt/adaptive-lighting/issues/1007) [#1237](https://github.com/basnijholt/adaptive-lighting/issues/1237) [#1333](https://github.com/basnijholt/adaptive-lighting/issues/1333)

Users want more control over how CT and brightness evolve through the day. Sub-requests:

- **Configurable CT curve shape** (#62, #892, #1237) — apply the same `natural`/`linear`/`tanh` modes that brightness already supports to color temp independently.
- **CT cap / ceiling** (#989, #795) — clamp CT from above so a room never exceeds e.g. 3400 K even at solar noon. ✅ *Already implemented as `override_max_color_temp` per light subentry. Needs documentation.*
- **Separate sunrise/sunset ramp speeds** (#813, #1333) — faster morning ramp for wake-up lights, slower evening wind-down; independently configurable durations.
- **Identical curve options for brightness and CT** (#1007) — users expect the same set of curve shapes for both axes.

**Implementation notes:**
- Add `CONF_COLOR_TEMP_MODE` (`default`/`linear`/`tanh`) to controller config alongside existing `CONF_BRIGHTNESS_MODE`. Wire through `CurveConfig` → `SunTracker.compute()`. Pure change in `sun_tracker.py` and `adaptation_engine.py`.
- Add `CONF_SUNRISE_DURATION_MINUTES` / `CONF_SUNSET_DURATION_MINUTES` to control the half-width of the ramp window around each event. ~3h.
- CT cap: document the existing `override_max_color_temp` subentry field in the README.

**Status:** ⬜ `color_temp_mode` and ramp duration config pending; CT cap already works

---

### 3. Light Group / Area / Device-ID Handling
**Score: 87** (💬62 + 👍25) · **6 issues**: [#978](https://github.com/basnijholt/adaptive-lighting/issues/978) [#1378](https://github.com/basnijholt/adaptive-lighting/issues/1378) [#891](https://github.com/basnijholt/adaptive-lighting/issues/891) [#1315](https://github.com/basnijholt/adaptive-lighting/issues/1315) [#1187](https://github.com/basnijholt/adaptive-lighting/issues/1187) [#451](https://github.com/basnijholt/adaptive-lighting/issues/451)

AL fails when lights are addressed via HA light groups, areas, labels, or Zigbee groups rather than entity IDs. Sub-requests:

- **`device_id` / `area_id` / `label_id` targets ignored** (#891, #1315) — `light.turn_on` calls using `device_id` or `area_id` are not intercepted, so lights turn on without AL values.
- **Automation-triggered group turn-on not adapted** (#1378) — AL adapts UI manual turn-ons but not automation-triggered ones using area targets.
- **Group brightness computed incorrectly** (#978) — when a group contains lights with mismatched states, AL applies wrong values.
- **Nested group manual state** (#1187) — `set_manual_control` on a group does not propagate to individual member entities.

**Implementation notes:**
- The interceptor currently reads `ATTR_ENTITY_ID`. Expand to also resolve `device_id`/`area_id`/`label_id` to entity IDs using `entity_registry` / `device_registry` / `area_registry`.
- After resolution, proceed as for entity IDs. High effort — these registries need careful async access.
- Estimated ~1 day.

**Status:** ⬜ `device_id`/`area_id` resolution not started

---

### 4. Lux / Weather Sensor as Brightness Input
**Score: 58** (💬8 + 👍50) · **4 issues**: [#1177](https://github.com/basnijholt/adaptive-lighting/issues/1177) [#811](https://github.com/basnijholt/adaptive-lighting/issues/811) [#1138](https://github.com/basnijholt/adaptive-lighting/issues/1138) [#904](https://github.com/basnijholt/adaptive-lighting/issues/904)

High 👍-to-comment ratio — many users silently upvote without discussing. On overcast days, time-derived brightness is too high; users want to feed an outdoor sensor to scale it down.

- **Outdoor lux sensor** (#1177, #811) — `lux_sensor_entity_id`; scale adaptive brightness by `min(1, lux / reference_lux)`.
- **Weather / cloud cover** (#1138) — same concept via a HA `weather.*` entity `cloud_coverage` attribute.
- **Solar power sensor proxy** (#904) — solar panel output wattage as a proxy for daylight intensity.

**Implementation notes:**
- Add optional `CONF_LUX_SENSOR_ENTITY_ID` to controller config.
- In `coordinator.async_refresh()`, if configured, read the sensor state and compute `lux_factor ∈ [0.0, 1.0]`.
- Pass `lux_factor` into `AdaptationEngine.compute()` as a scalar applied to final brightness. Engine stays pure (no HA dependency, accepts a float).
- Weather variant: same pattern, read `cloud_coverage` from a `weather.*` entity. ~4h total.

**Status:** ⬜ Not started

---

### 5. Sleep Mode Improvements
**Score: 67** (💬30 + 👍37) · **10 issues**: [#1263](https://github.com/basnijholt/adaptive-lighting/issues/1263) [#953](https://github.com/basnijholt/adaptive-lighting/issues/953) [#915](https://github.com/basnijholt/adaptive-lighting/issues/915) [#836](https://github.com/basnijholt/adaptive-lighting/issues/836) [#858](https://github.com/basnijholt/adaptive-lighting/issues/858) [#854](https://github.com/basnijholt/adaptive-lighting/issues/854) [#841](https://github.com/basnijholt/adaptive-lighting/issues/841) [#771](https://github.com/basnijholt/adaptive-lighting/issues/771) [#737](https://github.com/basnijholt/adaptive-lighting/issues/737) [#1199](https://github.com/basnijholt/adaptive-lighting/issues/1199)

Sleep mode works but has a cluster of rough edges. Sub-requests:

- **Turn off instead of dim** (#854, #1199, #915) — when `sleep_brightness` reaches 0 (or a new `sleep_turn_off` boolean), emit `light.turn_off` rather than `light.turn_on` at 1%. Lights that can't dim below 1% should be off in sleep mode.
- **Sleep transition duration broken** (#841) — `sleep_transition` setting is ignored; lights jump to sleep values instantly. `transition_override` needs to be wired through `set_sleep_mode()`.
- **Don't re-adapt already-on lights when toggling sleep** (#737) — toggling sleep mode should only affect lights turned on *after* the toggle when `only_once` is active.
- **Additional named presets beyond sleep** (#1263, #953) — users want "Work", "Movie", "Relax" — configurable static presets similar to sleep mode.
- **Hardware moonlight / night mode** (#836, #858) — use Xiaomi/Yeelight's built-in low-power night mode instead of dimming via AL.

**Implementation notes:**
- `sleep_turn_off`: in `LightController.async_apply()`, when `sleep_active` and `sleep_brightness == 0` (or flag set), emit `light.turn_off`. Add `CONF_SLEEP_TURN_OFF` boolean. ~1h.
- Sleep transition: pass `sleep_transition` as `transition_override` in `coordinator.set_sleep_mode()` → `async_refresh()`. ~1h.
- `only_once` + sleep: track `pending_sleep_mode_change` on the controller; `handle_state_changed` applies sleep values on next off→on instead of immediately.
- Named presets: generalises sleep mode into a `preset: str | None` field on `ManagedLight` + dict of preset configs in controller options + `set_preset` service. ~1 day.

**Status:** ⬜ Not started

---

### 6. Per-Light Config Overrides (Offset, Correction)
**Score: 54** (💬37 + 👍17) · **5 issues**: [#1428](https://github.com/basnijholt/adaptive-lighting/issues/1428) [#1073](https://github.com/basnijholt/adaptive-lighting/issues/1073) [#102](https://github.com/basnijholt/adaptive-lighting/issues/102) [#1370](https://github.com/basnijholt/adaptive-lighting/issues/1370) [#88](https://github.com/basnijholt/adaptive-lighting/issues/88)

Users want to bias individual lights relative to the controller curve rather than replacing the curve entirely. Sub-requests:

- **Brightness scaling / offset** (#102, #1073) — e.g. bathroom always 20% dimmer than the controller value.
- **CT correction** (#1428) — bulb measures 200 K off; apply a fixed offset to compensate for miscalibration.
- **Min/max offset** (#1370) — shift the brightness/CT envelope without replacing the absolute values.
- **Invert brightness** (#88) — for lights in rooms with lots of daylight: be dim in the morning, bright at night. 19 comments — high standalone engagement.

**Implementation notes:**
- `LightOverrides` (in `managed_light.py`) already holds absolute override values. Add: `brightness_offset_pct` (−50…+50) and `color_temp_offset_kelvin` (−500…+500).
- Apply in `AdaptationEngine.compute()` after controller values are computed, clamp to valid range.
- Brightness inversion: add `CONF_INVERT_BRIGHTNESS: bool`. If set, `final_brightness = max_brightness - (computed_brightness - min_brightness)`.
- Pure change in `adaptation_engine.py` + config flow + subentry schema. ~2–3h.

**Status:** ⬜ Not started

---

### 7. Adapt on Physical Switch / Power-Cycle Turn-On
**Score: 53** (💬41 + 👍12) · **5 issues**: [#307](https://github.com/basnijholt/adaptive-lighting/issues/307) [#791](https://github.com/basnijholt/adaptive-lighting/issues/791) [#824](https://github.com/basnijholt/adaptive-lighting/issues/824) [#868](https://github.com/basnijholt/adaptive-lighting/issues/868) [#860](https://github.com/basnijholt/adaptive-lighting/issues/860)

When a smart bulb is physically power-cycled (dumb wall switch), it reappears as `unavailable → on`. The interceptor does not fire for this path — only `_async_handle_state_change` sees it — so AL waits for the next timer tick before adapting.

- **Unavailable → on** (#307) — most requested issue in cluster; bulb comes back online and AL doesn't adapt immediately.
- **Hard power-cycle after manual control** (#824) — bulb resumes its last firmware brightness; AL doesn't adapt it.
- **Matter / Hue bridge delays** (#791) — similar but specific to Matter devices with slow state reporting.

**Implementation notes:**
- In `_async_handle_state_change`, when `just_turned_on`, schedule `hass.async_create_task(self.async_refresh([entity_id], transition_override=0))`.
- Guard against double-adaptation when the interceptor already handled the turn-on: set `ManagedLight.intercepted_turn_on = True` in the interceptor and clear it in `handle_state_changed`; skip the state-change refresh if the flag is set.
- Low effort, high impact. ~1h.

**Status:** ⬜ Not started

---

### 8. Dim-to-Warm Mode (CT Follows Brightness)
**Score: 50** (💬44 + 👍6) · **3 issues**: [#78](https://github.com/basnijholt/adaptive-lighting/issues/78) [#1033](https://github.com/basnijholt/adaptive-lighting/issues/1033) [#1024](https://github.com/basnijholt/adaptive-lighting/issues/1024)

Issue #78 has 43 comments — the most-commented individual issue in the repo. When brightness decreases, CT automatically shifts warmer, mirroring Apple HomeKit Adaptive Lighting and incandescent behaviour.

- CT is computed as a function of brightness rather than (or in addition to) time of day.
- At `max_brightness` → use `max_color_temp`; at `min_brightness` → use `min_color_temp`.
- When brightness is manually set, CT should still track it.

**Implementation notes:**
- Add `CONF_DIM_TO_WARM: bool` to controller config (or `brightness_mode: dim_to_warm`).
- In `AdaptationEngine.compute()`, when enabled, override time-derived CT: `ct = lerp(min_ct, max_ct, brightness_pct / 100)`.
- When `brightness_manual` is set, still compute CT from the current brightness value — this is the expected UX.
- Pure change in `adaptation_engine.py`. ~3–4h.

**Status:** ⬜ Not started

---

### 9. Flash / Flicker on Update
**Score: 50** (💬41 + 👍9) · **3 issues**: [#44](https://github.com/basnijholt/adaptive-lighting/issues/44) [#207](https://github.com/basnijholt/adaptive-lighting/issues/207) [#1373](https://github.com/basnijholt/adaptive-lighting/issues/1373)

Visible flash when AL updates an already-on light or when a periodic refresh fires.

- **General flash at update** (#44) — brief cold-white flash before CT is applied; brightness resets to default.
- **Tradfri cycle** (#207) — IKEA Tradfri cycles brightness on every AL interval because of the split-command workaround.
- **Race in `separate_turn_on_commands`** (#1373) — 0% brightness flash from a race between the two split commands.

**Implementation notes:**
- The interceptor in this rewrite injects brightness + CT in a single `light.turn_on` at turn-on time — eliminates flash at turn-on.
- The periodic refresh path (`LightController.async_apply`) must always include a `transition` value so the change is gradual. Verify this is currently the case.
- The Tradfri off-to-on workaround uses a two-step sequence (turn on at minimum brightness with the target color and `transition=0`, then ramp brightness up). The brief precursor at brightness=1 is inherent to the parallel-transition limitation: when a single command transitions both brightness and color, Zigbee bridges work around the firmware by switching brightness instantly and only transitioning the color. Document it clearly.

**Status:** ⬜ Verify periodic refresh `transition` is always set; Tradfri flash is by design

---

### 10. Zigbee / Network Congestion on Simultaneous Updates
**Score: 43** (💬41 + 👍2) · **2 issues**: [#996](https://github.com/basnijholt/adaptive-lighting/issues/996) [#939](https://github.com/basnijholt/adaptive-lighting/issues/939)

Many lights updating simultaneously at the timer tick floods Zigbee coordinators. Users resort to running duplicate AL controllers with staggered intervals as a workaround.

- **Z2M congestion** (#996) — 35 comments; Z2MQTT can't keep up; lights partially miss commands.
- **Explicit jitter option** (#939) — request for `update_jitter_seconds` config that distributes updates randomly within a window.

**Implementation notes:**
- Add `CONF_UPDATE_JITTER` (int, 0–30 s, default 0) to controller config.
- In `_on_controller_tick`, before each `light_controller.async_apply()` call, add `await asyncio.sleep(random.uniform(0, jitter_seconds))`.
- Pure change in `coordinator.py` + config constants. ~2h.

**Status:** ⬜ Not started

---

### 11. RGBWW / RGB Color Mode Support
**Score: 37** (💬30 + 👍7) · **7 issues**: [#289](https://github.com/basnijholt/adaptive-lighting/issues/289) [#1008](https://github.com/basnijholt/adaptive-lighting/issues/1008) [#856](https://github.com/basnijholt/adaptive-lighting/issues/856) [#118](https://github.com/basnijholt/adaptive-lighting/issues/118) [#131](https://github.com/basnijholt/adaptive-lighting/issues/131) [#898](https://github.com/basnijholt/adaptive-lighting/issues/898) [#1350](https://github.com/basnijholt/adaptive-lighting/issues/1350)

Lights using `ColorMode.RGBWW`, `RGBW`, or `RGB` don't support `color_temp_kelvin` natively. AL currently skips CT adaptation for these lights.

- **RGBWW CT emulation** (#289) — convert adaptive CT to RGBWW via HA's `color_temperature_to_rgbww`.
- **RGBW in sleep mode** (#1008) — sleep mode doesn't set warm colour on RGBW lights.
- **RGB + CCT mix in groups** (#856) — groups with mixed colour modes need per-member handling.

**Implementation notes:**
- Add `supports_rgbww: bool` and `supports_rgbw: bool` to `LightCapabilities` in `capability_checker.py`.
- In `AdaptationEngine.compute()`, when `supports_rgbww` and not `supports_color_temp`: call `color_util.color_temperature_to_rgbww(ct_kelvin, ...)` and emit `rgbww_color` in the service call.
- RGBW: similar via `color_util.color_temperature_to_rgbw`. ~4h.

**Status:** ⬜ Not started

---

### 12. Controller Templates / Duplicate Settings
**Score: 34** (💬21 + 👍13) · **5 issues**: [#1035](https://github.com/basnijholt/adaptive-lighting/issues/1035) [#1339](https://github.com/basnijholt/adaptive-lighting/issues/1339) [#796](https://github.com/basnijholt/adaptive-lighting/issues/796) [#812](https://github.com/basnijholt/adaptive-lighting/issues/812) [#132](https://github.com/basnijholt/adaptive-lighting/issues/132)

Users with many rooms set up identical or near-identical controllers and want a way to copy or inherit them.

- **Duplicate controller** (#1035, #1339) — copy an existing config entry to start a new one pre-populated.
- **Global defaults / master controller** (#796, #132) — a base controller whose values are inherited by child controllers.

**Implementation notes:**
- HA's config flow supports pre-populating a new flow from existing entry data. Wire a "Duplicate" option into the config entry options menu. ~2h.
- Global defaults: requires a two-tier config model (base controller → inheriting controller); higher effort.

**Status:** ⬜ Duplicate entry: ~2h; global defaults: deferred

---

## Low-Hanging Fruit Summary

Quick wins: well-scoped, isolated changes with the best effort-to-impact ratio.

| # | Feature | Upstream | Score | Effort | Notes |
|---|---|---|---|---|---|
| LHF-1 | **Adapt on physical switch turn-on** | #307 #791 #824 | 53 | ~1h | `handle_state_changed` fires `async_refresh` on `just_turned_on` with interceptor guard |
| LHF-2 | **Sleep transition duration** | #841 | 7 | ~1h | Pass `sleep_transition` as `transition_override` in `set_sleep_mode()` |
| LHF-3 | **Sleep turn-off at 0% brightness** | #854 #1199 #915 | 23 | ~1h | Emit `light.turn_off` when `sleep_brightness == 0`; add `CONF_SLEEP_TURN_OFF` boolean |
| LHF-4 | **Zigbee update jitter** | #939 #996 | 43 | ~2h | `random.uniform(0, jitter_s)` sleep before each tick; new `CONF_UPDATE_JITTER` |
| LHF-5 | **Color temp curve mode** | #62 #892 #1237 | 93 | ~2h | Add `CONF_COLOR_TEMP_MODE` mirroring `CONF_BRIGHTNESS_MODE`; wire through `CurveConfig` |
| LHF-6 | **Per-light brightness offset** | #102 #1370 | 54 | ~2h | Add `brightness_offset_pct` to `LightOverrides`; apply + clamp in `AdaptationEngine` |
| LHF-7 | **Persistent manual control across off→on** | #1051 | 5 | ~1h | `CONF_KEEP_MANUAL_ON_TURN_OFF` flag; skip `reset_manual()` on turn-off when set |
| LHF-8 | **Duplicate controller** | #1035 #1339 | 34 | ~2h | Pre-populate new config flow from existing entry data |
| LHF-9 | **Document CT cap** | #989 #795 | 19 | 30 min | `override_max_color_temp` already works; add README section |
| LHF-10 | **Document brightness-only manual control** | #889 #290 | 16 | 30 min | `adapt_unspecified` already does this; add README section |

---

## Already Implemented in This Rewrite

These upstream requests are satisfied by the current architecture but need documentation:

| Upstream | Feature | Status |
|---|---|---|
| #889 #290 | Brightness-only vs color-only manual control | ✅ `adapt_unspecified` + per-attribute `ManualState` |
| #989 #795 | Per-room CT cap | ✅ `override_max_color_temp` on light subentry |
| #102 | Per-light min/max brightness override (absolute) | ✅ `override_min/max_brightness` on light subentry |
| (this session) | Turn-on with explicit brightness respects caller value | ✅ Fixed; brightness marked manual, CT still adapts |

---

## Maintenance Burden: Regression After HA Updates

Not a feature cluster — reflects ongoing compatibility cost.

**Score: 171** (💬158 + 👍13) · **6 issues**: [#1203](https://github.com/basnijholt/adaptive-lighting/issues/1203) [#769](https://github.com/basnijholt/adaptive-lighting/issues/769) [#1056](https://github.com/basnijholt/adaptive-lighting/issues/1056) [#954](https://github.com/basnijholt/adaptive-lighting/issues/954) [#1070](https://github.com/basnijholt/adaptive-lighting/issues/1070) [#1135](https://github.com/basnijholt/adaptive-lighting/issues/1135)

The upstream AL integration breaks regularly after HA point releases because it relies on private HA internals (internal service call data structures, `hass.data` keys, etc.). Issues report: adaptation stops, colour temp reverts, reload required after every HA update.

**Relevance to this rewrite:**
- The interceptor in this rewrite uses `hass.services._services` (private). This is the same fragility vector. Monitor for breakage on each HA release.
- The `params` sub-key pattern (`call.data["params"]`) is particularly fragile — if the HA light domain changes its preprocessing, the interceptor will silently fail.
- Mitigation: add an integration test that fails loudly if the interceptor does not fire (already present as `test_interceptor_respects_explicit_brightness_on_turn_on`).

---

## Out of Scope

| Issue | Reason |
|---|---|
| [#131](https://github.com/basnijholt/adaptive-lighting/issues/131) RGB sunrise scene | Generative colour scene; different product surface |
| [#1286](https://github.com/basnijholt/adaptive-lighting/issues/1286) Remote GPS / multi-location | Multi-location HA setup; separate config entry design |
| [#907](https://github.com/basnijholt/adaptive-lighting/issues/907) Fully custom time-point sequences | Open-ended scripting; better handled by HA automations |
| [#947](https://github.com/basnijholt/adaptive-lighting/issues/947) Proxy light entity | Alternative architecture; conflicts with interceptor model |
| [#1178](https://github.com/basnijholt/adaptive-lighting/issues/1178) Port to HA core | Upstream governance decision |

---

## Suggested Implementation Order

Priority = engagement ÷ effort, weighted by "can start now without blockers":

1. **LHF-1** Physical switch adapt — 1h, isolated, high-impact for dumb-switch users
2. **LHF-2** Sleep transition — 1h, clear UX bug fix
3. **LHF-3** Sleep turn-off — 1h, 23 👍 silent demand
4. **LHF-4** Zigbee jitter — 2h, unblocks large Zigbee deployments
5. **LHF-5** CT curve mode — 2h, addresses cluster #2, re-uses existing infrastructure
6. **LHF-6** Per-light brightness offset — 2h, addresses cluster #6
7. **#8 Dim-to-warm** — 3–4h, most-commented single issue (#78, 43 comments)
8. **#3 Group device_id/area_id resolution** — 1 day, addresses cluster #3
9. **#5 Sleep presets** — 1 day, generalises sleep mode into N named presets
10. **#10 RGBWW support** — 4h, expands hardware compatibility
11. **#4 Lux sensor** — 4h, 50 👍 silent demand
