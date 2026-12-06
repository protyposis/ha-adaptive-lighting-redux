from __future__ import annotations

from unittest.mock import MagicMock, patch

import homeassistant.helpers.device_registry as dr_mod
import homeassistant.helpers.entity_registry as er_mod

from custom_components.adaptive_lighting_redux.const import WorkaroundType
from custom_components.adaptive_lighting_redux.light_workarounds import resolve_workaround_type

from .helpers import make_hass_with_device, make_hass_with_via_chain, make_mock_registries


def test_resolve_detects_tradfri() -> None:
    hass, entity_registry, device_registry = make_hass_with_device("IKEA of Sweden", "TRADFRI bulb E27 WS opal 980lm")
    with (
        patch.object(er_mod, "async_get", return_value=entity_registry),
        patch.object(dr_mod, "async_get", return_value=device_registry),
    ):
        result = resolve_workaround_type(hass, "light.ikea_bulb")
    assert result == WorkaroundType.TRADFRI


def test_resolve_detects_tradfri_case_insensitive() -> None:
    hass, entity_registry, device_registry = make_hass_with_device("ikea", "tradfri GU10")
    with (
        patch.object(er_mod, "async_get", return_value=entity_registry),
        patch.object(dr_mod, "async_get", return_value=device_registry),
    ):
        result = resolve_workaround_type(hass, "light.ikea_gu10")
    assert result == WorkaroundType.TRADFRI


def test_resolve_returns_none_for_non_tradfri() -> None:
    hass, entity_registry, device_registry = make_hass_with_device("Philips", "Hue White A19")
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


def test_resolve_detects_tradfri_z2m_via_bridge_ancestor() -> None:
    hass, entity_registry, device_registry = make_hass_with_via_chain(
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
    hass, entity_registry, device_registry = make_hass_with_via_chain(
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


def test_resolve_kajplats_routes_to_kajplats_regardless_of_bridge() -> None:
    mock_er, mock_dr = make_mock_registries("IKEA of Sweden", "KAJPLATS E27 WS globe 1521lm")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds._is_connected_via_zigbee2mqtt",
            return_value=False,
        ),
    ):
        result = resolve_workaround_type(hass, "light.kajplats")
    assert result == WorkaroundType.KAJPLATS


def test_resolve_tradfri_via_z2m_unchanged() -> None:
    mock_er, mock_dr = make_mock_registries("IKEA of Sweden", "TRADFRI bulb E27 WS opal 1000lm")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds._is_connected_via_zigbee2mqtt",
            return_value=True,
        ),
    ):
        result = resolve_workaround_type(hass, "light.tradfri_z2m")
    assert result == WorkaroundType.TRADFRI_Z2M


def test_resolve_tradfri_direct_unchanged() -> None:
    mock_er, mock_dr = make_mock_registries("IKEA of Sweden", "TRADFRI bulb E27 WS opal 1000lm")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
        patch(
            "custom_components.adaptive_lighting_redux.light_workarounds._is_connected_via_zigbee2mqtt",
            return_value=False,
        ),
    ):
        result = resolve_workaround_type(hass, "light.tradfri_direct")
    assert result == WorkaroundType.TRADFRI


def test_resolve_non_ikea_returns_none() -> None:
    mock_er, mock_dr = make_mock_registries("Signify Netherlands B.V.", "LCT001")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
    ):
        result = resolve_workaround_type(hass, "light.hue")
    assert result == WorkaroundType.NONE


def test_resolve_ikea_non_tradfri_non_kajplats_returns_none() -> None:
    mock_er, mock_dr = make_mock_registries("IKEA of Sweden", "TRETAKT smart plug")
    hass = MagicMock()
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_er),
        patch("homeassistant.helpers.device_registry.async_get", return_value=mock_dr),
    ):
        result = resolve_workaround_type(hass, "light.tretakt")
    assert result == WorkaroundType.NONE
