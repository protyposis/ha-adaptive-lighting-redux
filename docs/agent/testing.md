# Agent Testing Contract

Use this when changing code, tests, or behavior.

## Definition of Done

A task is **not complete** until `scripts/check` passes with zero errors:

```bash
scripts/check
```

It runs, in order:

1. Lint (`ruff check`)
2. Type check (`mypy --strict` on integration source; `mypy` on tests)
3. Format check (`ruff format --check`)
4. JSON format check (`scripts/format-json --check`)
5. Unit tests (`scripts/test-unit`)
6. Integration tests (`scripts/test-integration`)

On the latest stable Home Assistant version, CI measures the two suites separately and combines their coverage data. This measures which integration code either suite exercised, while preserving the separate test results and pytest environments. `config_flow.py` must be fully covered; every other integration module must exceed 95%. The GitHub Actions run summary shows coverage per module, and same-repository PRs get an updated comment with the total and a link to that report.

To reproduce from the repository root:

```bash
source scripts/env
TEST_COVERAGE=1 scripts/test-unit
TEST_COVERAGE=1 scripts/test-integration
uv run coverage combine
uv run coverage report --show-missing
uv run python scripts/check-coverage
```

When fixing or writing a test, run **only that test first** before the full suite:

```bash
# Unit test (fast feedback):
scripts/test-unit -k test_name -q

# Integration test (fast feedback):
scripts/test-integration -k test_name -v
```

Only proceed to `scripts/check` once the targeted test passes.

## Warnings and suppressions

Fix every error. Keep exceptions limited to the cases documented in [`typing.md`](typing.md).

Fix all pytest warnings before declaring completion. Warnings such as `@pytest.mark.asyncio` on a non-async function, deprecated fixture usage, or unclosed event loops are treated as errors.

## Integration tests

Integration tests in `tests/integration/` run against a real in-process Home Assistant instance via Home Assistant's `pytest-homeassistant` package. Keep its dev pin in sync with the Home Assistant Core pin. CI also runs the full suite against the minimum version declared in `hacs.json`. No devcontainer or running daemon is required.

```bash
scripts/test-integration          # first run installs the pinned Home Assistant and fixtures
scripts/test-integration -q       # subsequent runs: ~1 s
scripts/test-integration -k name  # filter by name
```

Pure logic gets unit tests. HA boundary behavior gets integration tests. Refactors that touch service interception, dispatcher events, registry/room caching, config updates, subentries, or runtime entity state are not complete with unit tests alone.

Performance refactors must include a regression test for the invalidation contract they change; see `tests/test_horizon_cache_threading.py` for the pattern.

## Runtime verification

If the HA dev instance is running after a runtime behavior change, follow the restart ownership rule in [`dev-instance.md`](dev-instance.md). Restart it only if this agent started the current instance.
