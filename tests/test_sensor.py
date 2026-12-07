# SPDX-License-Identifier: Apache-2.0 OR GPL-2.0-only
"""Tests for the Heatmiser Neo sensor platform."""

from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from unittest.mock import patch

from custom_components.heatmiserneo.coordinator import HeatmiserNeoData
from neohubapi.neohub import ATTR_DEVICES, NeoHubConnectionError, NeoStat
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.const import STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant


@pytest.mark.freeze_time("2026-11-11 21:00:00+00:00")
@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_sensor_entities(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_hub: SimpleNamespace,
    snapshot_platform: Callable[[str, Platform], Awaitable[None]],
) -> None:
    """Test sensor entities for the Kitchen and Hot Water zones."""
    with (
        patch("custom_components.heatmiserneo.NeoHub", return_value=mock_hub),
        patch("custom_components.heatmiserneo.PLATFORMS", [Platform.SENSOR]),
    ):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert isinstance(config_entry.runtime_data, HeatmiserNeoData)
    await snapshot_platform(config_entry.entry_id, Platform.SENSOR)


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
@pytest.mark.parametrize(
    ("first_error", "second_error"),
    [
        pytest.param(NeoHubConnectionError, TimeoutError, id="connection-error"),
        pytest.param(TimeoutError, NeoHubConnectionError, id="timeout"),
    ],
)
async def test_sensor_availability_after_failed_polls(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_hub: SimpleNamespace,
    first_error: type[Exception],
    second_error: type[Exception],
) -> None:
    """Keep known sensor values for two failed polls and recover on success."""
    with (
        patch("custom_components.heatmiserneo.NeoHub", return_value=mock_hub),
        patch("custom_components.heatmiserneo.PLATFORMS", [Platform.SENSOR]),
    ):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    coordinator = config_entry.runtime_data.coordinator
    temperature_sensor = "sensor.kitchen_kitchen_current_temperature"
    assert hass.states.get(temperature_sensor).state == "21.0"

    initial_data = mock_hub.get_all_live_data.return_value
    thermostat, *other_devices = initial_data[ATTR_DEVICES]
    recovered_thermostat = NeoStat(
        mock_hub, SimpleNamespace(**(vars(thermostat._data_) | {"ACTUAL_TEMP": "22.0"}))
    )
    recovered_data = initial_data | {
        ATTR_DEVICES: [recovered_thermostat, *other_devices]
    }
    mock_hub.get_all_live_data.side_effect = [
        first_error(),
        second_error(),
        initial_data,
        first_error(),
        second_error(),
        first_error(),
        recovered_data,
    ]

    for expected_temperature in (
        "21.0",
        "21.0",
        "21.0",
        "21.0",
        "21.0",
        STATE_UNAVAILABLE,
        "22.0",
    ):
        await coordinator.async_refresh()
        assert hass.states.get(temperature_sensor).state == expected_temperature
