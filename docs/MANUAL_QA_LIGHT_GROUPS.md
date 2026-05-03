# Manual QA — HA Light Group Support

## Setup
1. Restart HA: `bash scripts/restart-ha`. (Marker: `echo HA_STARTED_BY_AGENT=1 > /tmp/ha_agent_started` if agent-started.)
2. Open `http://localhost:8123` → Developer Tools → Services.

## Test A — Group turn_on fanout
Paste:
```yaml
service: light.turn_on
target:
  entity_id: light.demo_cross_controller_group
```
Check `logs/ha-dev.log` for:
```bash
grep -n "Applying adaptation to light.demo_white_ct:" logs/ha-dev.log
grep -n "Applying adaptation to light.demo_rgbw:" logs/ha-dev.log
grep -n "Applying adaptation to light.demo_white_only:" logs/ha-dev.log
```
Pass: all 3 children log an adaptation line, and the controller-A vs controller-B color-temp values differ. Fail: any child is missing or all 3 show the same patch.

## Test B — Group toggle split
Prime one child on:
```yaml
service: light.turn_on
target:
  entity_id: light.demo_white_ct
```
Then toggle the group:
```yaml
service: light.toggle
target:
  entity_id: light.demo_cross_controller_group
```
Check `logs/ha-dev.log` for:
```bash
grep -n "Applying adaptation to light.demo_rgbw:" logs/ha-dev.log
grep -n "Applying adaptation to light.demo_white_only:" logs/ha-dev.log
grep -n "Applying adaptation to light.demo_tradfri:" logs/ha-dev.log
```
Pass: the primed child turns off, the other 3 children turn on adaptively, and there is no fresh adaptation line for `light.demo_white_ct` after the toggle. Fail: any child stays on unexpectedly or an off child is not adapted.

## Test C — Nested group
Paste:
```yaml
service: light.turn_on
target:
  entity_id: light.demo_nested_group
```
Check `logs/ha-dev.log` for:
```bash
grep -n "Applying adaptation to light.demo_white_ct:" logs/ha-dev.log
grep -n "Applying adaptation to light.demo_rgbw:" logs/ha-dev.log
grep -n "Applying adaptation to light.demo_white_only:" logs/ha-dev.log
grep -n "Applying adaptation to light.demo_tradfri:" logs/ha-dev.log
```
Pass: all 4 leaf lights adapt. Fail: any leaf is skipped.

## Test D — Config flow rejection
Open the AL subentry add flow and select `light.demo_cross_controller_group`.
Pass: the form shows `light_is_group` and refuses to attach the group entity. Fail: the group entity is accepted as a managed light.

## Test E — Explicit brightness on group is manual-marked per child
Paste:
```yaml
service: light.turn_on
target:
  entity_id: light.demo_cross_controller_group
data:
  brightness: 100
```
Check the entity states for `sensor.alx_demo_white_ct`, `sensor.alx_demo_rgbw`, `sensor.alx_demo_white_only`, and `sensor.alx_demo_tradfri`.
Pass: each sensor shows manual brightness set, and the next adaptation preserves that manual brightness. Fail: any child loses the manual mark or gets overwritten immediately.

## Test F — Independent direct turn_on
Paste:
```yaml
service: light.turn_on
target:
  entity_id: light.demo_rgbw
```
Check `logs/ha-dev.log` for:
```bash
grep -n "Applying adaptation to light.demo_rgbw:" logs/ha-dev.log
```
Pass: the single light adapts normally. Fail: the call fans out to unrelated lights or skips adaptation.
