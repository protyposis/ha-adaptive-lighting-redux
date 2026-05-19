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
