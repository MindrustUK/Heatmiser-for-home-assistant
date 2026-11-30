# SPDX-License-Identifier: Apache-2.0 OR GPL-2.0-only
"""Tests for the Heatmiser Neo entity setup helpers."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from custom_components.heatmiserneo.const import DOMAIN
from custom_components.heatmiserneo.coordinator import HeatmiserNeoCoordinator
from custom_components.heatmiserneo.entity import async_setup_entities
from neohubapi.neohub import ATTR_DEVICES, ATTR_SYSTEM
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er


async def test_entity_setup_adds_unknown_serial_and_cleans_stale_entities(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test fallback serials create entities without blocking registry cleanup."""
    assert config_entry.unique_id
    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, f"{config_entry.unique_id}_known")},
        serial_number="known",
    )
    entity_registry = er.async_get(hass)
    existing_entity = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{config_entry.unique_id}_known_temperature",
        config_entry=config_entry,
        device_id=device.id,
    )
    unknown_device = SimpleNamespace(
        device_id=42, serial_number="UNKNOWN-42", device_type=7, write_count=0
    )
    unknown_type_device = SimpleNamespace(
        device_id=43, serial_number="UNKNOWN-43", device_type=None, write_count=0
    )
    updated_type_device = SimpleNamespace(
        device_id=43, serial_number="UNKNOWN-43", device_type=7, write_count=0
    )
    new_unknown_device = SimpleNamespace(
        device_id=44, serial_number="UNKNOWN-44", device_type=7, write_count=0
    )
    device_without_type = SimpleNamespace(
        device_id=45, serial_number="known-45", device_type=None, write_count=0
    )
    device_with_type = SimpleNamespace(
        device_id=45, serial_number="known-45", device_type=7, write_count=0
    )
    hub = SimpleNamespace(
        _host="test-hub",
        get_all_live_data=AsyncMock(
            side_effect=[
                {
                    ATTR_DEVICES: [
                        unknown_device,
                        unknown_type_device,
                        device_without_type,
                    ],
                    ATTR_SYSTEM: SimpleNamespace(),
                },
                {
                    ATTR_DEVICES: [
                        unknown_device,
                        updated_type_device,
                        new_unknown_device,
                        device_with_type,
                    ],
                    ATTR_SYSTEM: SimpleNamespace(),
                },
                {
                    ATTR_DEVICES: [
                        unknown_device,
                        updated_type_device,
                        new_unknown_device,
                        device_with_type,
                    ],
                    ATTR_SYSTEM: SimpleNamespace(),
                },
            ]
        ),
    )
    coordinator = HeatmiserNeoCoordinator(hass, config_entry, hub)
    await coordinator.async_refresh()
    config_entry.runtime_data = SimpleNamespace(coordinator=coordinator)

    add_entities = Mock()
    create_entities = Mock(
        side_effect=[
            [SimpleNamespace(unique_id="unknown-entity")],
            [SimpleNamespace(unique_id="new-unknown-entity")],
        ]
    )
    await async_setup_entities(
        hass,
        config_entry,
        add_entities,
        Platform.SENSOR,
        None,
        create_entities,
    )

    create_entities.assert_called_once_with([unknown_device])
    assert entity_registry.async_get(existing_entity.entity_id) is None
    assert device_registry.async_get(device.id) is None

    late_entity = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{config_entry.unique_id}_late_entity",
        config_entry=config_entry,
    )
    await coordinator.async_refresh()

    assert create_entities.call_count == 2
    assert create_entities.call_args_list[1].args[0] == [
        new_unknown_device,
        device_with_type,
    ]

    await coordinator.async_refresh()

    assert create_entities.call_count == 2
    assert entity_registry.async_get(late_entity.entity_id) is not None


async def test_entity_setup_adds_replacement_device_with_same_serial(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test a replacement device is added when its ID changes but serial does not."""
    original_device = SimpleNamespace(
        device_id=42, serial_number="known-42", device_type=7, write_count=0
    )
    replacement_device = SimpleNamespace(
        device_id=43, serial_number="known-42", device_type=7, write_count=0
    )
    hub = SimpleNamespace(
        _host="test-hub",
        get_all_live_data=AsyncMock(
            side_effect=[
                {
                    ATTR_DEVICES: [original_device],
                    ATTR_SYSTEM: SimpleNamespace(),
                },
                {
                    ATTR_DEVICES: [replacement_device],
                    ATTR_SYSTEM: SimpleNamespace(),
                },
            ]
        ),
    )
    coordinator = HeatmiserNeoCoordinator(hass, config_entry, hub)
    await coordinator.async_refresh()
    config_entry.runtime_data = SimpleNamespace(coordinator=coordinator)

    create_entities = Mock(
        side_effect=[
            [SimpleNamespace(unique_id="original-entity")],
            [SimpleNamespace(unique_id="replacement-entity")],
        ]
    )
    await async_setup_entities(
        hass,
        config_entry,
        Mock(),
        Platform.SENSOR,
        None,
        create_entities,
    )

    create_entities.assert_called_once_with([original_device])

    await coordinator.async_refresh()

    assert create_entities.call_count == 2
    assert create_entities.call_args_list[1].args[0] == [replacement_device]
