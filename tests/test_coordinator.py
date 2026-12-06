# SPDX-License-Identifier: Apache-2.0 OR GPL-2.0-only
"""Tests for the Heatmiser Neo coordinator."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from custom_components.heatmiserneo.const import DOMAIN
from custom_components.heatmiserneo.coordinator import HeatmiserNeoCoordinator
from neohubapi.neohub import ATTR_DEVICES, ATTR_SYSTEM, NeoHubConnectionError
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr


async def test_setup_retries(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_hub: SimpleNamespace,
) -> None:
    """Test a setup_retry is raised on hub connection failure."""
    mock_hub.get_all_live_data.side_effect = NeoHubConnectionError("Connection lost")

    with patch("custom_components.heatmiserneo.NeoHub", return_value=mock_hub):
        assert not await hass.config_entries.async_setup(config_entry.entry_id)

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert config_entry.error_reason_translation_domain == DOMAIN
    assert config_entry.error_reason_translation_key == "cannot_connect"


async def test_coordinator_fetches_system_data_when_bulk_response_has_none(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test system data is fetched separately when missing from the bulk response."""
    system_data = SimpleNamespace(CORF="C", GLOBAL_SYSTEM_TYPE="HEAT_ONLY")
    hub = SimpleNamespace(
        _host="test-hub",
        get_all_live_data=AsyncMock(return_value={ATTR_DEVICES: [], ATTR_SYSTEM: None}),
        get_system=AsyncMock(return_value=system_data),
    )
    coordinator = HeatmiserNeoCoordinator(hass, config_entry, hub)

    await coordinator.async_refresh()

    hub.get_system.assert_awaited_once()
    assert coordinator.system_data is system_data


async def test_coordinator_keeps_device_when_serial_and_type_are_missing(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test an unknown serial and device type do not remove a known device."""
    assert config_entry.unique_id
    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, f"{config_entry.unique_id}_known")},
        serial_number="known",
    )
    known_device = SimpleNamespace(
        device_id=42, serial_number="known", device_type=7, write_count=0
    )
    unknown_device = SimpleNamespace(
        device_id=42, serial_number="UNKNOWN-42", device_type=None, write_count=0
    )
    hub = SimpleNamespace(
        _host="test-hub",
        get_all_live_data=AsyncMock(
            side_effect=[
                {ATTR_DEVICES: [known_device], ATTR_SYSTEM: SimpleNamespace()},
                {ATTR_DEVICES: [unknown_device], ATTR_SYSTEM: SimpleNamespace()},
            ]
        ),
    )
    coordinator = HeatmiserNeoCoordinator(hass, config_entry, hub)

    await coordinator.async_refresh()
    await coordinator.async_refresh()

    assert device_registry.async_get(device.id) is not None
    assert coordinator.data[0]["42"].serial_number == "known"
    assert coordinator.data[0]["42"].device_type is None


async def test_coordinator_removes_unknown_identity_when_serial_is_resolved(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test a device is recreated after its fallback serial is replaced."""
    assert config_entry.unique_id
    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, f"{config_entry.unique_id}_UNKNOWN-42")},
        serial_number="UNKNOWN-42",
    )
    unknown_device = SimpleNamespace(
        device_id=42, serial_number="UNKNOWN-42", device_type=7, write_count=0
    )
    known_device = SimpleNamespace(
        device_id=42, serial_number="known", device_type=7, write_count=0
    )
    hub = SimpleNamespace(
        _host="test-hub",
        get_all_live_data=AsyncMock(
            side_effect=[
                {ATTR_DEVICES: [unknown_device], ATTR_SYSTEM: SimpleNamespace()},
                {ATTR_DEVICES: [known_device], ATTR_SYSTEM: SimpleNamespace()},
            ]
        ),
    )
    coordinator = HeatmiserNeoCoordinator(hass, config_entry, hub)

    await coordinator.async_refresh()
    await coordinator.async_refresh()

    assert device_registry.async_get(device.id) is None
    assert coordinator.data[0]["42"].serial_number == "known"
