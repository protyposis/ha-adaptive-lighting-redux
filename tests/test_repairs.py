"""Unit tests for the repairs flow."""

# pyright: reportMissingImports=false, reportUnknownParameterType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownMemberType=false, reportMissingTypeArgument=false, reportPrivateUsage=false, reportUntypedFunctionDecorator=false, reportUnusedCallResult=false, reportArgumentType=false, reportMissingParameterType=false
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from custom_components.adaptive_lighting_redux.const import (
    CONF_LIGHT_ENTITY_ID,
    DOMAIN,
    ENTRY_TYPE_SIMULATED,
    SUBENTRY_TYPE_LIGHT,
)
from custom_components.adaptive_lighting_redux.repairs import (
    ISSUE_PREFIX,
    MissingLightRepairFlow,
    _issue_id,
    async_check_entry,
    async_create_fix_flow,
)


def _make_subentry(subentry_id: str, entity_id: str, *, light: bool = True) -> MagicMock:
    sub = MagicMock()
    sub.subentry_id = subentry_id
    sub.subentry_type = SUBENTRY_TYPE_LIGHT if light else "other"
    sub.data = {CONF_LIGHT_ENTITY_ID: entity_id} if entity_id is not None else {}
    return sub


def _make_entry(entry_id: str, subentries: dict, *, simulated: bool = False) -> MagicMock:
    entry = MagicMock()
    entry.entry_id = entry_id
    entry.title = "Living Room"
    entry.subentries = subentries
    entry.data = {"entry_type": ENTRY_TYPE_SIMULATED} if simulated else {}
    return entry


def _make_hass(known_state_ids: set[str], known_registry_ids: set[str]) -> tuple[MagicMock, MagicMock]:
    hass = MagicMock()
    hass.states = MagicMock()
    hass.states.get = MagicMock(side_effect=lambda eid: MagicMock() if eid in known_state_ids else None)

    registry = MagicMock()
    registry.async_get = MagicMock(side_effect=lambda eid: MagicMock() if eid in known_registry_ids else None)

    er_module = MagicMock()
    er_module.async_get = MagicMock(return_value=registry)
    return hass, er_module


def test_issue_id_format() -> None:
    assert _issue_id("entry1", "sub1") == f"{ISSUE_PREFIX}entry1_sub1"


def test_check_entry_skips_simulated_entries() -> None:
    hass, er_module = _make_hass(set(), set())
    entry = _make_entry("e1", {"s1": _make_subentry("s1", "light.gone")}, simulated=True)

    with (
        patch("custom_components.adaptive_lighting_redux.repairs.er", er_module),
        patch("custom_components.adaptive_lighting_redux.repairs.ir") as ir_module,
    ):
        async_check_entry(hass, entry)

    ir_module.async_create_issue.assert_not_called()
    ir_module.async_delete_issue.assert_not_called()


def test_check_entry_creates_issue_for_missing_entity() -> None:
    hass, er_module = _make_hass(set(), set())
    sub = _make_subentry("sub1", "light.gone")
    entry = _make_entry("entry1", {"sub1": sub})

    with (
        patch("custom_components.adaptive_lighting_redux.repairs.er", er_module),
        patch("custom_components.adaptive_lighting_redux.repairs.ir") as ir_module,
    ):
        async_check_entry(hass, entry)

    ir_module.async_create_issue.assert_called_once()
    kwargs = ir_module.async_create_issue.call_args.kwargs
    assert kwargs["translation_key"] == "missing_light"
    assert kwargs["data"] == {"entry_id": "entry1", "subentry_id": "sub1"}
    assert kwargs["translation_placeholders"]["entity_id"] == "light.gone"
    assert kwargs["translation_placeholders"]["controller_name"] == "Living Room"
    assert kwargs["is_fixable"] is True
    ir_module.async_delete_issue.assert_not_called()


def test_check_entry_clears_issue_when_entity_present_in_state() -> None:
    hass, er_module = _make_hass({"light.living"}, set())
    sub = _make_subentry("sub1", "light.living")
    entry = _make_entry("entry1", {"sub1": sub})

    with (
        patch("custom_components.adaptive_lighting_redux.repairs.er", er_module),
        patch("custom_components.adaptive_lighting_redux.repairs.ir") as ir_module,
    ):
        async_check_entry(hass, entry)

    ir_module.async_create_issue.assert_not_called()
    ir_module.async_delete_issue.assert_called_once()
    args = ir_module.async_delete_issue.call_args.args
    assert args[1] == DOMAIN
    assert args[2] == _issue_id("entry1", "sub1")


def test_check_entry_clears_issue_when_entity_present_in_registry_only() -> None:
    hass, er_module = _make_hass(set(), {"light.living"})
    sub = _make_subentry("sub1", "light.living")
    entry = _make_entry("entry1", {"sub1": sub})

    with (
        patch("custom_components.adaptive_lighting_redux.repairs.er", er_module),
        patch("custom_components.adaptive_lighting_redux.repairs.ir") as ir_module,
    ):
        async_check_entry(hass, entry)

    ir_module.async_create_issue.assert_not_called()
    ir_module.async_delete_issue.assert_called_once()


def test_check_entry_treats_empty_entity_id_as_missing() -> None:
    hass, er_module = _make_hass(set(), set())
    sub = _make_subentry("sub1", "")
    entry = _make_entry("entry1", {"sub1": sub})

    with (
        patch("custom_components.adaptive_lighting_redux.repairs.er", er_module),
        patch("custom_components.adaptive_lighting_redux.repairs.ir") as ir_module,
    ):
        async_check_entry(hass, entry)

    ir_module.async_create_issue.assert_called_once()
    kwargs = ir_module.async_create_issue.call_args.kwargs
    assert kwargs["translation_placeholders"]["entity_id"] == "(unset)"


def test_check_entry_ignores_non_light_subentries() -> None:
    hass, er_module = _make_hass(set(), set())
    sub = _make_subentry("sub1", "light.gone", light=False)
    entry = _make_entry("entry1", {"sub1": sub})

    with (
        patch("custom_components.adaptive_lighting_redux.repairs.er", er_module),
        patch("custom_components.adaptive_lighting_redux.repairs.ir") as ir_module,
    ):
        async_check_entry(hass, entry)

    ir_module.async_create_issue.assert_not_called()
    ir_module.async_delete_issue.assert_not_called()


def test_check_entry_handles_mixed_subentries() -> None:
    hass, er_module = _make_hass({"light.alive"}, set())
    entry = _make_entry(
        "entry1",
        {
            "ok": _make_subentry("ok", "light.alive"),
            "gone": _make_subentry("gone", "light.gone"),
        },
    )

    with (
        patch("custom_components.adaptive_lighting_redux.repairs.er", er_module),
        patch("custom_components.adaptive_lighting_redux.repairs.ir") as ir_module,
    ):
        async_check_entry(hass, entry)

    assert ir_module.async_create_issue.call_count == 1
    assert ir_module.async_delete_issue.call_count == 1
    create_args = ir_module.async_create_issue.call_args.args
    assert create_args[2] == _issue_id("entry1", "gone")


@pytest.mark.asyncio
async def test_create_fix_flow_returns_missing_light_handler() -> None:
    flow = await async_create_fix_flow(
        MagicMock(),
        _issue_id("e1", "s1"),
        {"entry_id": "e1", "subentry_id": "s1"},
    )
    assert isinstance(flow, MissingLightRepairFlow)
    assert flow._entry_id == "e1"
    assert flow._subentry_id == "s1"


@pytest.mark.asyncio
async def test_create_fix_flow_rejects_unknown_issue_id() -> None:
    with pytest.raises(ValueError, match="unknown repair"):
        await async_create_fix_flow(MagicMock(), "some_other_issue", {"entry_id": "e", "subentry_id": "s"})


@pytest.mark.asyncio
async def test_create_fix_flow_rejects_missing_data() -> None:
    with pytest.raises(ValueError, match="missing repair data"):
        await async_create_fix_flow(MagicMock(), _issue_id("e", "s"), None)
    with pytest.raises(ValueError, match="missing repair data"):
        await async_create_fix_flow(MagicMock(), _issue_id("e", "s"), {"entry_id": "e"})


@pytest.mark.asyncio
async def test_create_fix_flow_rejects_non_string_data() -> None:
    with pytest.raises(ValueError, match="invalid repair data"):
        await async_create_fix_flow(
            MagicMock(),
            _issue_id("e", "s"),
            {"entry_id": "e", "subentry_id": 123},
        )


@pytest.mark.asyncio
async def test_repair_flow_aborts_when_entry_gone() -> None:
    hass = MagicMock()
    hass.config_entries.async_get_entry = MagicMock(return_value=None)
    flow = MissingLightRepairFlow("entry1", "sub1")
    flow.hass = hass

    result = await flow.async_step_confirm()

    assert result.get("type") == "abort"
    assert result.get("reason") == "entry_gone"


@pytest.mark.asyncio
async def test_repair_flow_aborts_when_subentry_gone() -> None:
    hass = MagicMock()
    entry = MagicMock()
    entry.subentries = {}
    hass.config_entries.async_get_entry = MagicMock(return_value=entry)
    flow = MissingLightRepairFlow("entry1", "sub1")
    flow.hass = hass

    result = await flow.async_step_confirm()

    assert result.get("type") == "abort"
    assert result.get("reason") == "subentry_gone"


@pytest.mark.asyncio
async def test_repair_flow_removes_subentry_on_confirm() -> None:
    hass = MagicMock()
    entry = MagicMock()
    sub = _make_subentry("sub1", "light.gone")
    entry.subentries = {"sub1": sub}
    hass.config_entries.async_get_entry = MagicMock(return_value=entry)
    flow = MissingLightRepairFlow("entry1", "sub1")
    flow.hass = hass

    result = await flow.async_step_confirm(user_input={})

    hass.config_entries.async_remove_subentry.assert_called_once_with(entry, "sub1")
    assert result.get("type") == "create_entry"


@pytest.mark.asyncio
async def test_repair_flow_shows_form_without_user_input() -> None:
    hass = MagicMock()
    entry = MagicMock()
    sub = _make_subentry("sub1", "light.gone")
    entry.subentries = {"sub1": sub}
    hass.config_entries.async_get_entry = MagicMock(return_value=entry)
    flow = MissingLightRepairFlow("entry1", "sub1")
    flow.hass = hass
    flow.handler = DOMAIN
    flow.issue_id = _issue_id("entry1", "sub1")

    issue = MagicMock()
    issue.translation_placeholders = {"entity_id": "light.gone", "controller_name": "Living Room"}
    issue_registry = MagicMock()
    issue_registry.async_get_issue = MagicMock(return_value=issue)

    with patch("custom_components.adaptive_lighting_redux.repairs.ir") as ir_module:
        ir_module.async_get = MagicMock(return_value=issue_registry)
        result = await flow.async_step_confirm(user_input=None)

    assert result.get("type") == "form"
    assert result.get("step_id") == "confirm"
    placeholders = result.get("description_placeholders") or {}
    assert placeholders["entity_id"] == "light.gone"
