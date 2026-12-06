# SPDX-License-Identifier: Apache-2.0 OR GPL-2.0-only
"""Tests for Heatmiser Neo config entry setup."""

from custom_components.heatmiserneo.const import DOMAIN
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_TOKEN, CONF_PORT
from homeassistant.core import HomeAssistant


@pytest.mark.parametrize(
    ("port", "token"),
    [
        pytest.param(4244, None, id="unsupported-port"),
        pytest.param(4243, None, id="missing-token"),
        pytest.param(4242, "test-token", id="token-on-legacy-port"),
    ],
)
async def test_setup_retries_when_hub_initialization_fails(
    hass: HomeAssistant, config_entry: MockConfigEntry, port: int, token: str | None
) -> None:
    """Test a setup_retry is raised on hub connection failure at setup."""
    hass.config_entries.async_update_entry(
        config_entry, data={**config_entry.data, CONF_PORT: port, CONF_API_TOKEN: token}
    )

    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert config_entry.error_reason_translation_domain == DOMAIN
    assert config_entry.error_reason_translation_key == "cannot_connect"
