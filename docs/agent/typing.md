# Agent Python and Typing

Use this before changing Python syntax that looks unusual, type-check suppressions, or tests with structural fakes.

## Python 3.14 syntax: do not fix

This project targets Python 3.14.2. Some valid 3.14 syntax looks invalid to anyone familiar only with 3.13 or earlier. Do not investigate or rewrite it if it already compiles, runs, and lints cleanly.

- **`except TypeError, ValueError:`** — In Python 3.14 this catches both exceptions as an unparenthesized tuple. It is not Python 2 syntax and not exception-variable shadowing. It is equivalent to `except (TypeError, ValueError):`. Older Python versions reject it as a `SyntaxError`, which is why older static-analysis assumptions can flag it.

If you wonder whether a line is valid Python, run this once and move on:

```bash
.venv/bin/python -c "compile(open('FILE').read(), 'FILE', 'exec')"
```

## Mypy scope

Integration source uses strict mypy. Tests use standard mypy checks, including checks inside unannotated helpers. Tests import the integration using `custom_components.adaptive_lighting_redux` so each source file has one module name.

## Approved test exceptions

`pyproject.toml` relaxes mypy's `arg-type` check for four modules that deliberately pass structural fakes at the Home Assistant boundary:

- `test_services.py`
- `test_controller.py`
- `test_global_interceptor.py`
- `test_hass_utils.py`

`test_controller.py` also replaces controller methods with mocks, so it disables `method-assign`. Keep other checks enabled and keep these exceptions scoped to the listed files.

## Failed alternatives to avoid repeating

Do not replace the structural fakes with `MagicMock(spec=Controller)` or many inline casts.

- `MagicMock(spec=Controller)` does not help. `Controller`, `ManagedLight`, and `LightAdapter` declare public attributes inside `__init__`, not on the class body. `spec=` rejects access to instance attributes, so spec'd mocks fail at first use.
- Inline `cast(Controller, SimpleNamespace(...))` at fixture boundaries plus `cast(AsyncMock, controller.async_set_manual_control)` at assertion sites trades one file-level suppression for many casts that erase the same type information. It does not add safety.
- The real `hass` fixture plus `MockConfigEntry` works for HA-owned types but does not replace structural fakes for our own classes. The original fixture benchmark measured roughly 70–80 ms of setup per test.
