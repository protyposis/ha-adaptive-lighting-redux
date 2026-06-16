# Agent Python and Pyright Exceptions

Use this before changing Python syntax that looks unusual, type-check suppressions, or tests with structural fakes.

## Python 3.14 syntax: do not fix

This project targets Python 3.14.2. Some valid 3.14 syntax looks invalid to anyone familiar only with 3.13 or earlier. Do not investigate or rewrite it if it already compiles, runs, and lints cleanly.

- **`except TypeError, ValueError:`** — In Python 3.14 this catches both exceptions as an unparenthesized tuple. It is not Python 2 syntax and not exception-variable shadowing. It is equivalent to `except (TypeError, ValueError):`. Older Python versions reject it as a `SyntaxError`, which is why older static-analysis assumptions can flag it.

If you wonder whether a line is valid Python, run this once and move on:

```bash
.venv/bin/python -c "compile(open('FILE').read(), 'FILE', 'exec')"
```

## Approved Pyright suppressions

These inline suppressions are intentional and must not be removed:

| Location | Suppression | Reason |
|---|---|---|
| `config_flow.py:393` | `# pyright: ignore[reportGeneralTypeIssues, reportCallIssue]` | HA `ConfigFlow(domain=DOMAIN)` uses a metaclass `__init_subclass__` pattern pyright cannot see through |

Four test files carry a single-rule `# pyright: reportArgumentType=false` header:

- `test_services.py`
- `test_controller.py`
- `test_global_interceptor.py`
- `test_hass_utils.py`

These suppress false positives from passing `SimpleNamespace` mocks where `HomeAssistant`, `Controller`, `ManagedLight`, or `LightAdapter` are annotated. Each header has a multi-line justification above it explaining the blocker.

Rules:

- Do not widen these headers.
- Do not add equivalent headers to other files.
- Fix the code instead unless the suppression is one of these documented cases.

## Failed alternatives to avoid repeating

Do not replace these headers with `MagicMock(spec=Controller)` or many inline casts.

- `MagicMock(spec=Controller)` does not help. `Controller`, `ManagedLight`, and `LightAdapter` declare public attributes inside `__init__`, not on the class body. `spec=` rejects access to instance attributes, so spec'd mocks fail at first use.
- Inline `cast(Controller, SimpleNamespace(...))` at fixture boundaries plus `cast(AsyncMock, controller.async_set_manual_control)` at assertion sites trades one file-level suppression for many casts that erase the same type information. It does not add safety.
- The real `hass` fixture from `pytest-homeassistant-custom-component` plus `MockConfigEntry` is viable for HA-owned types, but it does not eliminate suppression for our structural fakes and adds roughly 70–80 ms per test. Migrate only deliberately, and keep the suppression header for our own type fakes.

The justification comments above each header record this finding so future agents do not repeat the migration cycle.
