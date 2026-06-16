# Agent Configuration Contracts

Use this when changing configuration, config flows, subentries, services, entities, dependencies, or user-facing docs.

## Documentation rule

When user-visible behavior, semantics, entities, services, or configuration change — or when a non-obvious design decision needs explaining to end users — update the matching page under `docs-site/src/content/docs/`.

The root `docs/` directory is for internal developer notes only; do **not** confuse it with the published docs site.

## Services

| Service | Description |
|---|---|
| `adaptive_lighting_redux.set_manual_control` | Enable/disable manual-control lock for specific lights or all lights of given controllers |

## Two-level configuration

- **Level 1 — Controller** (`ConfigEntry`): global settings, including temperature range, brightness range, curve, offsets, sleep mode, and intervals.
- **Level 2 — Light** (`ConfigSubentry`): per-light overrides and control modes.

## Schema parity contract: YAML ↔ UI

Any change to a controller config field must touch all three in the same commit:

1. `config_flow.py` for UI
2. `__init__.py` `CONTROLLER_SCHEMA` for YAML
3. `tests/test_yaml_schema.py` for rejection tests

Reviewers must reject schema changes that touch only one of the three. Current parity audit: [`../audits/schema-parity.md`](../audits/schema-parity.md).

## Auto-split light groups

Picking a light group entity in `LightSubentryFlow.async_step_user` does not create one subentry pointing at the group. Instead the flow:

1. Recursively expands the group to leaf light entity ids via `expand_light_groups`.
2. Skips members already attached to any controller using `_get_all_attached_light_ids(hass)` with no exclude, so this is cross-controller.
3. Routes to `confirm_split`, which renders members to add and members to skip.
4. On submit, calls `hass.config_entries.async_add_subentry` once per new member and aborts with `auto_split_complete`.

If every group member is already attached, the flow aborts immediately with `auto_split_no_new_members` instead of showing confirmation.

The reconfigure path (`async_step_reconfigure`) deliberately does not auto-split. Mutating one subentry into N is not sensible reconfigure behavior, so it continues to surface the `light_is_group` form error.

Auto-created subentries get only `{light_entity_id, workaround=auto}` in their data dict. Per-light overrides are not bulk-applied and must be set individually via reconfigure.

## Dependency policy

Do not add new runtime `requirements` entries in `manifest.json`. Runtime dependencies must already be bundled with Home Assistant: `homeassistant`, `astral`, and `voluptuous`.

Dev-only packages go in `pyproject.toml` under `[dependency-groups] dev`.
