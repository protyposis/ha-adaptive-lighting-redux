from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from homeassistant.helpers.device_registry import DeviceEntry


def make_hass() -> MagicMock:
    hass = MagicMock()
    hass.services = MagicMock()
    hass.services.async_call = AsyncMock()
    return hass


def make_hass_with_device(manufacturer: str, model: str) -> tuple[MagicMock, MagicMock, MagicMock]:
    entity_entry = MagicMock()
    entity_entry.device_id = "device_1"

    device = MagicMock(spec=DeviceEntry)
    device.manufacturer = manufacturer
    device.model = model

    entity_registry = MagicMock()
    entity_registry.async_get = MagicMock(return_value=entity_entry)

    device_registry = MagicMock()
    device_registry.async_get = MagicMock(return_value=device)

    hass = MagicMock()

    return hass, entity_registry, device_registry


def make_hass_with_via_chain(
    manufacturer: str,
    model: str,
    chain: list[tuple[str, set[tuple[str, str]]]],
) -> tuple[MagicMock, MagicMock, MagicMock]:
    entity_entry = MagicMock()
    entity_entry.device_id = chain[0][0]

    devices: dict[str, MagicMock] = {}
    for index, (device_id, identifiers) in enumerate(chain):
        device = MagicMock(spec=DeviceEntry)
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


def make_mock_registries(
    manufacturer: str,
    model: str,
) -> tuple[MagicMock, MagicMock]:
    mock_entity_entry = SimpleNamespace(device_id="dev-1")
    mock_er = MagicMock()
    mock_er.async_get.return_value = mock_entity_entry
    mock_device = MagicMock(
        spec=DeviceEntry,
        id="dev-1",
        manufacturer=manufacturer,
        model=model,
        identifiers=set(),
        via_device_id=None,
    )
    mock_dr = MagicMock()
    mock_dr.async_get.return_value = mock_device
    return mock_er, mock_dr
