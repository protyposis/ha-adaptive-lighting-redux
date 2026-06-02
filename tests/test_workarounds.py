from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import homeassistant.helpers.device_registry as dr_mod
import homeassistant.helpers.entity_registry as er_mod
import pytest
from adaptive_lighting_redux.const import WorkaroundType
from adaptive_lighting_redux.light_workarounds import (
    NoWorkaround,
    TradfriWorkaround,
    TradfriZ2MWorkaround,
    _coerce_transition,
    get_workaround,
    resolve_workaround_type,
)
from adaptive_lighting_redux.light_workarounds.kajplats import KajplatsWorkaround


def make_hass() -> MagicMock:
    hass = MagicMock()
    hass.services = MagicMock()
    hass.services.async_call = AsyncMock()
    return hass


@pytest.mark.asyncio
async def test_no_workaround_refresh_single_call() -> None:
    hass = make_hass()
    plugin = NoWorkaround()
    await plugin.async_apply_refresh(hass, "light.test", {"brightness": 200, "color_temp_kelvin": 3000})
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.test", "brightness": 200, "color_temp_kelvin": 3000},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_no_workaround_initial_single_call() -> None:
    hass = make_hass()
    plugin = NoWorkaround()
    await plugin.async_apply_initial(
        hass, "light.test", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 5}
    )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.test", "brightness": 200, "color_temp_kelvin": 3000, "transition": 5},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_splits_brightness_and_color() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=50)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await plugin.async_apply_refresh(
            hass,
            "light.ikea",
            {"brightness": 180, "color_temp_kelvin": 4000, "transition": 1},
        )
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    first_data = calls[0][0][2]
    assert "brightness" in first_data
    assert "color_temp_kelvin" not in first_data
    assert first_data["transition"] == pytest.approx(0.5)
    second_data = calls[1][0][2]
    assert "color_temp_kelvin" in second_data
    assert "brightness" not in second_data
    assert second_data["transition"] == pytest.approx(0.5)
    mock_sleep.assert_called_once_with(pytest.approx(0.55))


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_no_split_when_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(hass, "light.ikea", {"brightness": 180})
    hass.services.async_call.assert_called_once()


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_no_split_when_only_color() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(hass, "light.ikea", {"color_temp_kelvin": 4000})
    hass.services.async_call.assert_called_once()


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_collapses_when_transition_zero() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await plugin.async_apply_initial(
            hass,
            "light.ikea",
            {"brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
        )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.ikea", "brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
        blocking=False,
    )
    mock_sleep.assert_not_called()


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_no_optimization_when_no_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 1
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data["color_temp_kelvin"] == 4000
    assert data["transition"] == 10


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_without_transition_uses_three_call_sequence() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000},
    )
    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list

    first = calls[0][0][2]
    assert first == {"entity_id": "light.ikea", "transition": 0, "brightness": 1}

    second = calls[1][0][2]
    assert second == {"entity_id": "light.ikea", "transition": 0, "color_temp_kelvin": 4000}

    third = calls[2][0][2]
    assert third == {"entity_id": "light.ikea", "brightness": 200}
    assert "transition" not in third


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_three_call_sequence_when_transition_and_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list

    first = calls[0][0][2]
    assert first == {"entity_id": "light.ikea", "transition": 0, "brightness": 1}

    second = calls[1][0][2]
    assert second == {"entity_id": "light.ikea", "transition": 0, "color_temp_kelvin": 4000}

    third = calls[2][0][2]
    assert third == {"entity_id": "light.ikea", "transition": 10, "brightness": 200}


@pytest.mark.asyncio
async def test_tradfri_z2m_initial_single_call_when_transition_and_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "transition": 10},
    )
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.ikea", "brightness": 200, "transition": 10},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_tradfri_z2m_refresh_preserves_total_wall_time() -> None:
    for t in [0.5, 1, 2, 4.9, 10]:
        hass = make_hass()
        plugin = TradfriZ2MWorkaround(split_delay_ms=50)
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await plugin.async_apply_refresh(
                hass,
                "light.ikea",
                {"brightness": 180, "color_temp_kelvin": 4000, "transition": t},
            )
        calls = hass.services.async_call.call_args_list
        assert calls[0][0][2]["transition"] == pytest.approx(t / 2), f"T={t}: first half wrong"
        assert calls[1][0][2]["transition"] == pytest.approx(t / 2), f"T={t}: second half wrong"
        mock_sleep.assert_called_once_with(pytest.approx(t / 2 + 0.05))


def test_get_workaround_none() -> None:
    plugin = get_workaround(WorkaroundType.NONE)
    assert isinstance(plugin, NoWorkaround)


def test_get_workaround_tradfri() -> None:
    plugin = get_workaround(WorkaroundType.TRADFRI)
    assert isinstance(plugin, TradfriWorkaround)


def test_get_workaround_tradfri_z2m() -> None:
    plugin = get_workaround(WorkaroundType.TRADFRI_Z2M)
    assert isinstance(plugin, TradfriZ2MWorkaround)


@pytest.mark.asyncio
async def test_tradfri_canonical_refresh_strips_user_transition() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(
        hass,
        "light.ikea",
        {"brightness": 180, "color_temp_kelvin": 4000, "transition": 45},
    )
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data["transition"] == 0
    assert data["brightness"] == 180
    assert data["color_temp_kelvin"] == 4000


@pytest.mark.asyncio
async def test_tradfri_canonical_refresh_strips_transition_with_only_brightness() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_refresh(hass, "light.ikea", {"brightness": 200, "transition": 30})
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data["transition"] == 0
    assert data["brightness"] == 200


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_three_call_sequence_when_transition_and_brightness() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {"entity_id": "light.ikea", "transition": 0, "brightness": 1}
    assert calls[1][0][2] == {"entity_id": "light.ikea", "transition": 0, "color_temp_kelvin": 4000}
    assert calls[2][0][2] == {"entity_id": "light.ikea", "transition": 10, "brightness": 200}


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_no_optimization_when_transition_zero() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000, "transition": 0},
    )
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data["transition"] == 0
    assert data["brightness"] == 200
    assert data["color_temp_kelvin"] == 4000


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_three_call_sequence_without_brightness() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"color_temp_kelvin": 4000, "transition": 10},
    )
    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {"entity_id": "light.ikea", "transition": 0, "brightness": 1}
    assert calls[1][0][2] == {"entity_id": "light.ikea", "transition": 0, "color_temp_kelvin": 4000}
    assert calls[2][0][2] == {"entity_id": "light.ikea", "transition": 10}


@pytest.mark.asyncio
async def test_tradfri_canonical_initial_without_transition_uses_three_call_sequence() -> None:
    hass = make_hass()
    plugin = TradfriWorkaround(split_delay_ms=0)
    await plugin.async_apply_initial(
        hass,
        "light.ikea",
        {"brightness": 200, "color_temp_kelvin": 4000},
    )
    assert hass.services.async_call.call_count == 3
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {"entity_id": "light.ikea", "transition": 0, "brightness": 1}
    assert calls[1][0][2] == {"entity_id": "light.ikea", "transition": 0, "color_temp_kelvin": 4000}
    third = calls[2][0][2]
    assert third == {"entity_id": "light.ikea", "brightness": 200}
    assert "transition" not in third


def _make_hass_with_device(manufacturer: str, model: str) -> tuple[MagicMock, MagicMock, MagicMock]:
    entity_entry = MagicMock()
    entity_entry.device_id = "device_1"

    device = MagicMock()
    device.manufacturer = manufacturer
    device.model = model

    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=entity_entry)

    device_registry = MagicMock()
    device_registry.async_get = MagicMock(return_value=device)

    hass = MagicMock()

    return hass, entity_registry, device_registry


def test_resolve_detects_tradfri() -> None:
    hass, entity_registry, device_registry = _make_hass_with_device("IKEA of Sweden", "TRADFRI bulb E27 WS opal 980lm")
    with (
        patch.object(er_mod, "async_get", return_value=entity_registry),
        patch.object(dr_mod, "async_get", return_value=device_registry),
    ):
        result = resolve_workaround_type(hass, "light.ikea_bulb")
    assert result == WorkaroundType.TRADFRI


def test_resolve_detects_tradfri_case_insensitive() -> None:
    hass, entity_registry, device_registry = _make_hass_with_device("ikea", "tradfri GU10")
    with (
        patch.object(er_mod, "async_get", return_value=entity_registry),
        patch.object(dr_mod, "async_get", return_value=device_registry),
    ):
        result = resolve_workaround_type(hass, "light.ikea_gu10")
    assert result == WorkaroundType.TRADFRI


def test_resolve_returns_none_for_non_tradfri() -> None:
    hass, entity_registry, device_registry = _make_hass_with_device("Philips", "Hue White A19")
    with (
        patch.object(er_mod, "async_get", return_value=entity_registry),
        patch.object(dr_mod, "async_get", return_value=device_registry),
    ):
        result = resolve_workaround_type(hass, "light.hue")
    assert result == WorkaroundType.NONE


def test_resolve_returns_none_when_no_device() -> None:
    entity_entry = MagicMock()
    entity_entry.device_id = None

    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=entity_entry)

    hass = MagicMock()
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        result = resolve_workaround_type(hass, "light.no_device")
    assert result == WorkaroundType.NONE


def test_resolve_returns_none_when_entity_unknown() -> None:
    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=None)

    hass = MagicMock()
    with patch.object(er_mod, "async_get", return_value=entity_registry):
        result = resolve_workaround_type(hass, "light.unknown")
    assert result == WorkaroundType.NONE


def _make_hass_with_via_chain(
    manufacturer: str,
    model: str,
    chain: list[tuple[str, set[tuple[str, str]]]],
) -> tuple[MagicMock, MagicMock, MagicMock]:
    """chain = [(device_id, identifiers), ...] starting at the light, walking via_device."""
    entity_entry = MagicMock()
    entity_entry.device_id = chain[0][0]

    devices: dict[str, MagicMock] = {}
    for index, (device_id, identifiers) in enumerate(chain):
        device = MagicMock()
        device.id = device_id
        device.identifiers = identifiers
        device.via_device_id = chain[index + 1][0] if index + 1 < len(chain) else None
        if index == 0:
            device.manufacturer = manufacturer
            device.model = model
        devices[device_id] = device

    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=entity_entry)

    device_registry = MagicMock()
    device_registry.async_get = MagicMock(side_effect=lambda did: devices.get(did))

    return MagicMock(), entity_registry, device_registry


def test_resolve_detects_tradfri_z2m_via_bridge_ancestor() -> None:
    hass, entity_registry, device_registry = _make_hass_with_via_chain(
        "IKEA of Sweden",
        "TRADFRI bulb E27",
        chain=[
            ("light_dev", set()),
            ("bridge_dev", {("mqtt", "zigbee2mqtt_bridge_0x00124b001234abcd")}),
        ],
    )
    with (
        patch.object(er_mod, "async_get", return_value=entity_registry),
        patch.object(dr_mod, "async_get", return_value=device_registry),
    ):
        assert resolve_workaround_type(hass, "light.ikea_via_z2m") == WorkaroundType.TRADFRI_Z2M


def test_resolve_returns_canonical_tradfri_when_no_z2m_bridge_in_chain() -> None:
    hass, entity_registry, device_registry = _make_hass_with_via_chain(
        "IKEA of Sweden",
        "TRADFRI bulb E27",
        chain=[
            ("light_dev", set()),
            ("zha_dev", {("zha", "00:11:22:33:44:55:66:77")}),
        ],
    )
    with (
        patch.object(er_mod, "async_get", return_value=entity_registry),
        patch.object(dr_mod, "async_get", return_value=device_registry),
    ):
        assert resolve_workaround_type(hass, "light.ikea_via_zha") == WorkaroundType.TRADFRI


def test_resolve_returns_none_when_device_entry_is_none() -> None:
    entity_entry = MagicMock()
    entity_entry.device_id = "device_1"

    device_registry = MagicMock()
    device_registry.async_get = MagicMock(return_value=None)

    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=entity_entry)

    hass = MagicMock()
    with (
        patch.object(er_mod, "async_get", return_value=entity_registry),
        patch.object(dr_mod, "async_get", return_value=device_registry),
    ):
        assert resolve_workaround_type(hass, "light.ghost") == WorkaroundType.NONE


@pytest.mark.asyncio
async def test_tradfri_z2m_split_delay_is_applied() -> None:
    hass = make_hass()
    plugin = TradfriZ2MWorkaround(split_delay_ms=10)
    await plugin.async_apply_refresh(
        hass,
        "light.ikea",
        {"brightness": 180, "color_temp_kelvin": 4000, "transition": 1},
    )
    assert hass.services.async_call.call_count == 2


def test_coerce_transition_bool_returns_zero() -> None:
    assert _coerce_transition(True) == 0
    assert _coerce_transition(False) == 0


def test_coerce_transition_float_passthrough() -> None:
    assert _coerce_transition(4.9) == pytest.approx(4.9)
    assert _coerce_transition(0.0) == 0


def test_coerce_transition_none_returns_zero() -> None:
    assert _coerce_transition(None) == 0


def test_get_workaround_with_kwargs_passes_them() -> None:
    plugin = get_workaround(WorkaroundType.TRADFRI_Z2M, split_delay_ms=99)
    assert isinstance(plugin, TradfriZ2MWorkaround)
    assert plugin._split_delay_ms == 99


# ---------------------------------------------------------------------------
# Kajplats tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_kajplats_initial_ramps_non_color_data_then_snaps_color_with_T() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    await wa.async_apply_initial(hass, "light.x", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 1})
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {"entity_id": "light.x", "brightness": 200, "transition": 1}
    assert calls[1][0][2] == {"entity_id": "light.x", "transition": 0, "color_temp_kelvin": 3000}


@pytest.mark.asyncio
async def test_kajplats_initial_brightness_only_uses_single_ramp() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    await wa.async_apply_initial(hass, "light.x", {"brightness": 200, "transition": 1})
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.x", "brightness": 200, "transition": 1},
        blocking=False,
    )


@pytest.mark.asyncio
async def test_kajplats_initial_color_only_turns_on_then_snaps_color() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    await wa.async_apply_initial(hass, "light.x", {"color_temp_kelvin": 3000, "transition": 1})
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2] == {"entity_id": "light.x", "transition": 1}
    assert calls[1][0][2] == {"entity_id": "light.x", "transition": 0, "color_temp_kelvin": 3000}


@pytest.mark.asyncio
async def test_kajplats_initial_single_call_when_T_zero() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await wa.async_apply_initial(hass, "light.x", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 0})
    hass.services.async_call.assert_called_once_with(
        "light",
        "turn_on",
        {"entity_id": "light.x", "brightness": 200, "color_temp_kelvin": 3000, "transition": 0},
        blocking=False,
    )
    mock_sleep.assert_not_called()


@pytest.mark.asyncio
async def test_kajplats_refresh_splits_T_half_with_delay() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=50)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await wa.async_apply_refresh(hass, "light.x", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 1})
    assert hass.services.async_call.call_count == 2
    calls = hass.services.async_call.call_args_list
    assert calls[0][0][2]["transition"] == pytest.approx(0.5)
    assert calls[1][0][2]["transition"] == pytest.approx(0.5)
    mock_sleep.assert_called_once_with(pytest.approx(0.55))


@pytest.mark.asyncio
async def test_kajplats_refresh_collapses_when_T_zero() -> None:
    hass = make_hass()
    wa = KajplatsWorkaround(split_delay_ms=0)
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await wa.async_apply_refresh(hass, "light.x", {"brightness": 200, "color_temp_kelvin": 3000, "transition": 0})
    hass.services.async_call.assert_called_once()
    data = hass.services.async_call.call_args_list[0][0][2]
    assert data.get("brightness") == 200
    assert data.get("color_temp_kelvin") == 3000
    assert "transition" not in data
    mock_sleep.assert_not_called()


# ---------------------------------------------------------------------------
# Resolver tests using patch
# ---------------------------------------------------------------------------


def _make_mock_registries(
    manufacturer: str,
    model: str,
) -> tuple[MagicMock, MagicMock]:
    mock_entity_entry = SimpleNamespace(device_id="dev-1")
    mock_er = MagicMock()
    mock_er.async_get.return_value = mock_entity_entry
    mock_device = SimpleNamespace(
        id="dev-1",
        manufacturer=manufacturer,
        model=model,
        identifiers=set(),
        via_device_id=None,
    )
    mock_dr = MagicMock()
    mock_dr.async_get.return_value = mock_device
    return mock_er, mock_dr


def test_resolve_kajplats_routes_to_kajplats_regardless_of_bridge() -> None:
    mock_er, mock_dr = _make_mock_registries("IKEA of Sweden", "KAJPLATS E27 WS globe 1521lm")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
        patch(
            "adaptive_lighting_redux.light_workarounds._is_connected_via_zigbee2mqtt",
            return_value=False,
        ),
    ):
        result = resolve_workaround_type(hass, "light.kajplats")
    assert result == WorkaroundType.KAJPLATS


def test_resolve_tradfri_via_z2m_unchanged() -> None:
    mock_er, mock_dr = _make_mock_registries("IKEA of Sweden", "TRADFRI bulb E27 WS opal 1000lm")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
        patch(
            "adaptive_lighting_redux.light_workarounds._is_connected_via_zigbee2mqtt",
            return_value=True,
        ),
    ):
        result = resolve_workaround_type(hass, "light.tradfri_z2m")
    assert result == WorkaroundType.TRADFRI_Z2M


def test_resolve_tradfri_direct_unchanged() -> None:
    mock_er, mock_dr = _make_mock_registries("IKEA of Sweden", "TRADFRI bulb E27 WS opal 1000lm")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
        patch(
            "adaptive_lighting_redux.light_workarounds._is_connected_via_zigbee2mqtt",
            return_value=False,
        ),
    ):
        result = resolve_workaround_type(hass, "light.tradfri_direct")
    assert result == WorkaroundType.TRADFRI


def test_resolve_non_ikea_returns_none() -> None:
    mock_er, mock_dr = _make_mock_registries("Signify Netherlands B.V.", "LCT001")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
    ):
        result = resolve_workaround_type(hass, "light.hue")
    assert result == WorkaroundType.NONE


def test_resolve_ikea_non_tradfri_non_kajplats_returns_none() -> None:
    mock_er, mock_dr = _make_mock_registries("IKEA of Sweden", "TRETAKT smart plug")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
    ):
        result = resolve_workaround_type(hass, "light.tretakt")
    assert result == WorkaroundType.NONE
