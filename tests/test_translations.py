# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingParameterType=false, reportMissingTypeArgument=false, reportAttributeAccessIssue=false, reportUnknownLambdaType=false, reportUntypedFunctionDecorator=false, reportAssignmentType=false
from __future__ import annotations

import json
from pathlib import Path

import pytest

INTEGRATION_ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "adaptive_lighting_redux"
EN_TRANSLATIONS_PATH = INTEGRATION_ROOT / "translations" / "en.json"


def _flatten(data: object, prefix: str = "") -> set[str]:
    if not isinstance(data, dict):
        return {prefix}
    keys: set[str] = set()
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        keys |= _flatten(value, path)
    return keys


@pytest.fixture
def en_translations() -> dict[str, object]:
    return json.loads(EN_TRANSLATIONS_PATH.read_text(encoding="utf-8"))


def test_strings_json_does_not_exist() -> None:
    """HA dev docs say 'Do not use strings.json for custom components'.

    The runtime translation loader (`homeassistant/helpers/translation.py`) only reads
    `translations/{language}.json` for custom integrations. Keeping a stale `strings.json`
    invites schema drift between the dev-source and the file the runtime actually uses,
    with no benefit. Edit `translations/en.json` directly.
    """
    assert not (INTEGRATION_ROOT / "strings.json").exists(), (
        "strings.json must not exist for this custom integration — "
        "edit translations/en.json directly (HA dev docs convention)"
    )


def test_light_subentry_reconfigure_successful_translation_present(en_translations: dict[str, object]) -> None:
    key = "config_subentries.light.abort.reconfigure_successful"
    assert key in _flatten(en_translations), (
        "translations/en.json must declare the reconfigure_successful abort key for light subentries — "
        "without it the edit-light dialog shows the raw translation key instead of a message."
    )
