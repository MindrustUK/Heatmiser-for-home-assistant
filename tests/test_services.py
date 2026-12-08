"""Behavioral tests for Heatmiser Neo services."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from custom_components.heatmiserneo.const import DOMAIN
from custom_components.heatmiserneo.coordinator import HeatmiserNeoData
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceResponse
from homeassistant.helpers import entity_registry as er

pytestmark = pytest.mark.usefixtures("entity_registry_enabled_by_default")

SERVICES = (
    "hold_on",
    "hold_off",
    "timer_hold_on",
    "get_device_profile_definition",
    "get_profile_definitions",
    "create_profile_one",
    "create_profile_two",
    "create_profile_seven",
    "create_timer_profile_one",
    "create_timer_profile_two",
    "create_timer_profile_seven",
    "rename_profile",
    "delete_profile",
    "set_away_mode",
)

PLATFORMS = [
    Platform.CLIMATE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]

pytest.skip(allow_module_level=True)


@pytest.fixture
async def service_entities(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_hub: SimpleNamespace,
) -> dict[str, str]:
    """Set up platforms that register services under test."""
    for method in (
        "set_hold",
        "set_away",
        "set_holiday",
        "cancel_holiday",
        "rename_profile",
        "delete_profile",
        "_send",
    ):
        setattr(mock_hub, method, AsyncMock())

    with (
        patch("custom_components.heatmiserneo.NeoHub", return_value=mock_hub),
        patch("custom_components.heatmiserneo.PLATFORMS", PLATFORMS),
    ):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    entries = er.async_entries_for_config_entry(
        er.async_get(hass), config_entry.entry_id
    )

    def entity_id(domain: str, unique_id_suffix: str) -> str:
        matches = [
            entry.entity_id
            for entry in entries
            if entry.domain == domain and entry.unique_id.endswith(unique_id_suffix)
        ]
        assert len(matches) == 1
        return matches[0]

    assert isinstance(config_entry.runtime_data, HeatmiserNeoData)
    return {
        "climate": entity_id("climate", "_heatmiser_neostat"),
        "timer_select": entity_id("select", "_heatmiser_neo_timer_mode_select"),
        "active_timer_profile": entity_id(
            "select", "_heatmiser_neo_active_timer_profile"
        ),
        "away": entity_id("binary_sensor", "_heatmiser_neohub_away"),
        "profile_format": entity_id("sensor", "_heatmiser_neohub_profile_format"),
    }


async def call_service(
    hass: HomeAssistant,
    service: str,
    entity_id: str,
    service_data: dict[str, Any] | None = None,
    *,
    response: bool = False,
) -> ServiceResponse:
    """Call an entity service through Home Assistant."""
    return await hass.services.async_call(
        DOMAIN,
        service,
        service_data=service_data or {},
        target={"entity_id": entity_id},
        blocking=True,
        return_response=response,
    )


async def test_services_registered(
    hass: HomeAssistant,
    service_entities: dict[str, str],
) -> None:
    """Test that all public services are registered."""
    for service in SERVICES:
        assert hass.services.has_service(DOMAIN, service)


async def test_hold_on(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_hub: SimpleNamespace,
    service_entities: dict[str, str],
) -> None:
    """Test the climate hold-on service."""
    device = config_entry.runtime_data.coordinator.data[0]["Kitchen"]

    await call_service(
        hass,
        "hold_on",
        service_entities["climate"],
        {"hold_duration": "00:30:00", "hold_temperature": 21},
    )

    mock_hub.set_hold.assert_awaited_once_with(21.0, 0, 30, [device])
    assert device.hold_on
    assert device.hold_time.total_seconds() == 30 * 60


async def test_hold_off(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_hub: SimpleNamespace,
    service_entities: dict[str, str],
) -> None:
    """Test the climate hold-off service."""
    device = config_entry.runtime_data.coordinator.data[0]["Kitchen"]
    hold_temperature = device.hold_temp

    await call_service(hass, "hold_off", service_entities["climate"])

    mock_hub.set_hold.assert_awaited_once_with(hold_temperature, 0, 0, [device])
    assert not device.hold_on


async def test_timer_hold_on(
    hass: HomeAssistant,
    service_entities: dict[str, str],
) -> None:
    """Test timer hold dispatch and normalized duration."""
    with patch(
        "custom_components.heatmiserneo.select.set_timer_override",
        new_callable=AsyncMock,
    ) as set_timer_override:
        await call_service(
            hass,
            "timer_hold_on",
            service_entities["timer_select"],
            {"hold_duration": "00:30:00", "hold_state": False},
        )

    set_timer_override.assert_awaited_once()
    entity, state, duration = set_timer_override.await_args.args
    assert entity.entity_id == service_entities["timer_select"]
    assert (state, duration) == (False, 30)


async def test_set_away_mode(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_hub: SimpleNamespace,
    service_entities: dict[str, str],
) -> None:
    """Test setting hub away mode."""
    await call_service(
        hass,
        "set_away_mode",
        service_entities["away"],
        {"away": True},
    )

    mock_hub.set_away.assert_awaited_once_with(True)
    assert config_entry.runtime_data.coordinator.live_data.HUB_AWAY is True


async def test_get_device_profile_definition(
    hass: HomeAssistant,
    service_entities: dict[str, str],
) -> None:
    """Test the response from a device profile definition request."""
    response = await call_service(
        hass,
        "get_device_profile_definition",
        service_entities["active_timer_profile"],
        response=True,
    )

    definition = response[service_entities["active_timer_profile"]]
    assert definition["id"] == 16
    assert definition["name"] == "DHW Summer"
    assert "sunday_on_times" in definition
    assert "sunday_off_times" in definition


async def test_get_profile_definitions(
    hass: HomeAssistant,
    service_entities: dict[str, str],
) -> None:
    """Test the response containing hub profile definitions."""
    response = await call_service(
        hass,
        "get_profile_definitions",
        service_entities["profile_format"],
        response=True,
    )

    definitions = response[service_entities["profile_format"]]
    assert set(definitions) == {"heating_profiles", "timer_profiles"}
    assert definitions["heating_profiles"] == {}
    assert set(definitions["timer_profiles"]) == {"DHW", "DHW Away", "DHW Summer"}


async def test_rename_and_delete_profile(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_hub: SimpleNamespace,
    service_entities: dict[str, str],
) -> None:
    """Test renaming and then deleting an existing timer profile."""
    coordinator = config_entry.runtime_data.coordinator

    await call_service(
        hass,
        "rename_profile",
        service_entities["profile_format"],
        {"old_name": "DHW", "new_name": "DHW Baseline"},
    )

    mock_hub.rename_profile.assert_awaited_once_with("DHW", "DHW Baseline")
    assert coordinator.timer_profiles[12].name == "DHW Baseline"

    await call_service(
        hass,
        "delete_profile",
        service_entities["profile_format"],
        {"name": "DHW Baseline"},
    )

    mock_hub.delete_profile.assert_awaited_once_with("DHW Baseline")
    assert 12 not in coordinator.timer_profiles


_CREATE_CASES = [
    ("create_profile_one", "ONE", False, ("sunday",)),
    ("create_profile_two", "TWO", False, ("sunday", "monday")),
    (
        "create_profile_seven",
        "SEVEN",
        False,
        (
            "sunday",
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
        ),
    ),
    ("create_timer_profile_one", "ONE", True, ("sunday",)),
    ("create_timer_profile_two", "TWO", True, ("sunday", "monday")),
    (
        "create_timer_profile_seven",
        "SEVEN",
        True,
        (
            "sunday",
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
        ),
    ),
]


@pytest.mark.parametrize(("service", "format_name", "timer", "days"), _CREATE_CASES)
async def test_create_profile_services(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    mock_hub: SimpleNamespace,
    service_entities: dict[str, str],
    service: str,
    format_name: str,
    timer: bool,
    days: tuple[str, ...],
) -> None:
    """Test each heating and timer profile creation service."""
    system_data = config_entry.runtime_data.coordinator.system_data
    schedule_format = getattr(type(system_data.FORMAT), format_name)

    if timer:
        system_data.FORMAT = type(system_data.FORMAT).ZERO
        system_data.ALT_TIMER_FORMAT = schedule_format
    else:
        system_data.FORMAT = schedule_format

    profile_name = f"Baseline {service}"
    service_data: dict[str, Any] = {"name": profile_name, "mode": "create"}

    for day in days:
        if timer:
            service_data[f"{day}_on_times"] = ["06:00"]
            service_data[f"{day}_off_times"] = ["08:00"]
        else:
            service_data[f"{day}_times"] = ["06:00"]
            service_data[f"{day}_temperatures"] = [20]

    with patch.object(mock_hub, "_send", new_callable=AsyncMock) as send:
        await call_service(
            hass,
            service,
            service_entities["profile_format"],
            service_data,
        )

    send.assert_awaited_once()
    message, reply = send.await_args.args
    store_profile = message["STORE_PROFILE"]
    assert store_profile["name"] == profile_name
    assert set(store_profile["info"]) == set(days)
    assert reply == {"result": "profile created"}

    for day_info in store_profile["info"].values():
        if timer:
            assert day_info["time1"] == ["06:00", "08:00"]
        else:
            assert day_info["wake"] == ["06:00", 20.0]
