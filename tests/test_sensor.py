# SPDX-License-Identifier: Apache-2.0 OR GPL-2.0-only
"""Tests for the Heatmiser Neo sensor platform."""

from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from unittest.mock import patch

from custom_components.heatmiserneo.coordinator import HeatmiserNeoData
from custom_components.heatmiserneo.sensor import _floor_sensor_supported
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.const import Platform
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


def test_floor_sensor_supported_excludes_none_and_sentinel():
    """Floor temperature sensor setup must not crash on None or sentinel.

    Devices without a floor sensor expose ``current_floor_temperature`` as
    ``None`` (attribute absent). Comparing ``None < 127`` raises ``TypeError``,
    which previously crashed sensor setup for the whole device. Devices with a
    floor probe not fitted report the Heatmiser sentinel ``127``/``127.5``,
    which must also be excluded as it is not a real reading.
    """
    assert _floor_sensor_supported(SimpleNamespace(current_floor_temperature=None)) is False
    assert _floor_sensor_supported(SimpleNamespace(current_floor_temperature=127)) is False
    assert _floor_sensor_supported(SimpleNamespace(current_floor_temperature=127.5)) is False
    assert _floor_sensor_supported(SimpleNamespace(current_floor_temperature=22.0)) is True
    assert _floor_sensor_supported(SimpleNamespace(current_floor_temperature=5.0)) is True
    assert _floor_sensor_supported(SimpleNamespace(current_floor_temperature=126.9)) is True
