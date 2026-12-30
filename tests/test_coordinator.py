# SPDX-License-Identifier: Apache-2.0 OR GPL-2.0-only
"""Tests for the Heatmiser Neo coordinator."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.heatmiserneo import coordinator as coordinator_module
from custom_components.heatmiserneo.const import DOMAIN
from custom_components.heatmiserneo.coordinator import HeatmiserNeoCoordinator
from neohubapi.neohub import ATTR_DEVICES, ATTR_SYSTEM
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr


@pytest.mark.parametrize("pending_count", [0x81, 0xC1])
async def test_write_pending_expires_and_handles_late_acknowledgement(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
    pending_count: int,
) -> None:
    """Allow fresh state after expiry while preserving acknowledgement tracking."""
    now = 0.0
    monkeypatch.setattr(coordinator_module, "monotonic", lambda: now)
    device = SimpleNamespace(device_id=42, serial_number="known", write_count=1)
    hub = SimpleNamespace(
        _host="test-hub",
        get_all_live_data=AsyncMock(
            return_value={ATTR_DEVICES: [device], ATTR_SYSTEM: SimpleNamespace()}
        ),
    )
    coordinator = HeatmiserNeoCoordinator(hass, config_entry, hub)

    await coordinator.async_refresh()
    assert not coordinator.has_write_pending(device)

    device.write_count = pending_count
    await coordinator.async_refresh()
    now = 179.99
    await coordinator.async_refresh()
    assert coordinator.has_write_pending(device)

    now = 180.0
    await coordinator.async_refresh()
    assert not coordinator.has_write_pending(device)
    now = 210.0
    await coordinator.async_refresh()
    assert not coordinator.has_write_pending(device)

    device.write_count = 1
    await coordinator.async_refresh()
    assert not coordinator.has_write_pending(device)

    device.write_count = pending_count
    await coordinator.async_refresh()
    assert coordinator.has_write_pending(device)
    device.write_count = 2
    await coordinator.async_refresh()
    assert not coordinator.has_write_pending(device)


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
