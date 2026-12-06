"""Tests for Roth Touchline config-entry lifecycle behavior."""

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.roth_touchline import (
    async_migrate_entry,
    async_remove_config_entry_device,
)
from custom_components.roth_touchline.const import (
    CONF_MAX_ZONES,
    CONF_UPDATE_INTERVAL,
    DOMAIN,
)
from custom_components.roth_touchline.hub import RothTouchlineCommunicationError
from custom_components.roth_touchline.xml_parser import RothTouchlineZone

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

ZONE_DATA = {
    "G0": RothTouchlineZone(
        zone_id="G0",
        name="Living room",
        current_temperature=20.5,
        target_temperature=21.0,
    )
}


def _config_entry(host: str, *, port: int = 80, version: int = 2) -> MockConfigEntry:
    """Create a configured Roth Touchline entry."""
    unique_id = host if version == 1 else f"{host}:{port}"
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"Roth Touchline ({host})",
        data={
            CONF_HOST: host,
            CONF_PORT: port,
            CONF_MAX_ZONES: 10,
            CONF_UPDATE_INTERVAL: 300,
        },
        unique_id=unique_id,
        version=version,
    )


async def _setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> AsyncMock:
    """Set up an entry with a mocked controller."""
    entry.add_to_hass(hass)
    with patch("custom_components.roth_touchline.RothTouchlineHub") as hub_class:
        hub = hub_class.return_value
        hub.get_zone_data = AsyncMock(return_value=ZONE_DATA)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return hub


async def test_setup_creates_read_only_sensors(hass: HomeAssistant) -> None:
    """A successful first refresh creates the three supported sensors."""
    entry = _config_entry("192.0.2.1")

    await _setup_entry(hass, entry)

    entity_registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED
    assert {entity.unique_id for entity in entries} == {
        "192.0.2.1:80_G0_current_temperature",
        "192.0.2.1:80_G0_target_temperature",
        "192.0.2.1:80_G0_last_seen",
    }
    assert all(
        (state := hass.states.get(entity.entity_id)) is not None
        and state.state != "unavailable"
        for entity in entries
    )


async def test_setup_strips_host(hass: HomeAssistant) -> None:
    """Whitespace stored in older entries does not end up in the request URL."""
    entry = _config_entry(" 192.0.2.1 ")
    entry.add_to_hass(hass)

    with patch("custom_components.roth_touchline.RothTouchlineHub") as hub_class:
        hub_class.return_value.get_zone_data = AsyncMock(return_value=ZONE_DATA)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert hub_class.call_args.args[1] == "192.0.2.1"


async def test_first_refresh_failure_retries_setup(hass: HomeAssistant) -> None:
    """A controller failure during initial refresh asks Home Assistant to retry."""
    entry = _config_entry("192.0.2.1")
    entry.add_to_hass(hass)

    with patch("custom_components.roth_touchline.RothTouchlineHub") as hub_class:
        hub_class.return_value.get_zone_data = AsyncMock(
            side_effect=RothTouchlineCommunicationError("offline")
        )
        assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(hass: HomeAssistant) -> None:
    """Unloading an entry unloads its platforms."""
    entry = _config_entry("192.0.2.1")
    await _setup_entry(hass, entry)

    assert await hass.config_entries.async_unload(entry.entry_id)

    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_reload_recreates_coordinator(hass: HomeAssistant) -> None:
    """Reloading an entry unloads and sets up the integration again."""
    entry = _config_entry("192.0.2.1")
    await _setup_entry(hass, entry)
    original_coordinator = entry.runtime_data

    with patch("custom_components.roth_touchline.RothTouchlineHub") as hub_class:
        hub_class.return_value.get_zone_data = AsyncMock(return_value=ZONE_DATA)
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not original_coordinator


async def test_two_controllers_can_use_the_same_zone_id(hass: HomeAssistant) -> None:
    """Controller identity keeps equal zone identifiers distinct."""
    first = _config_entry("192.0.2.1")
    second = _config_entry("192.0.2.2")
    await _setup_entry(hass, first)
    await _setup_entry(hass, second)

    entity_registry = er.async_get(hass)
    first_ids = {
        entity.unique_id
        for entity in er.async_entries_for_config_entry(entity_registry, first.entry_id)
    }
    second_ids = {
        entity.unique_id
        for entity in er.async_entries_for_config_entry(
            entity_registry, second.entry_id
        )
    }

    assert first_ids
    assert second_ids
    assert first_ids.isdisjoint(second_ids)


async def test_version_one_identifiers_are_migrated(hass: HomeAssistant) -> None:
    """Existing entity history is retained when controller identity is introduced."""
    entry = _config_entry("192.0.2.1", version=1)
    entry.add_to_hass(hass)
    entity_registry = er.async_get(hass)
    legacy_entity = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{DOMAIN}_G0_current_temperature",
        config_entry=entry,
        suggested_object_id="roth_touchline_living_room_current_temperature",
    )
    device_registry = dr.async_get(hass)
    legacy_device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "G0")},
    )

    assert await async_migrate_entry(hass, entry)

    assert entry.version == 2
    assert entry.unique_id == "192.0.2.1:80"
    assert entity_registry.async_get(legacy_entity.entity_id).unique_id == (
        "192.0.2.1:80_G0_current_temperature"
    )
    assert device_registry.async_get(legacy_device.id).identifiers == {
        (DOMAIN, "192.0.2.1:80_G0")
    }


async def test_newer_entry_version_is_refused(hass: HomeAssistant) -> None:
    """An entry written by a newer release is not loaded after a downgrade."""
    entry = _config_entry("192.0.2.1", version=3)
    entry.add_to_hass(hass)

    assert not await async_migrate_entry(hass, entry)
    assert entry.version == 3


async def test_version_one_entry_upgrade_keeps_entity(hass: HomeAssistant) -> None:
    """After upgrading, the existing entity (and its history) keeps reporting."""
    entry = _config_entry("192.0.2.1", version=1)
    entry.add_to_hass(hass)
    entity_registry = er.async_get(hass)
    legacy_entity = entity_registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{DOMAIN}_G0_current_temperature",
        config_entry=entry,
        suggested_object_id="roth_touchline_living_room_current_temperature",
    )

    with patch("custom_components.roth_touchline.RothTouchlineHub") as hub_class:
        hub_class.return_value.get_zone_data = AsyncMock(return_value=ZONE_DATA)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.version == 2
    migrated = entity_registry.async_get(legacy_entity.entity_id)
    assert migrated is not None
    assert migrated.id == legacy_entity.id
    assert migrated.unique_id == "192.0.2.1:80_G0_current_temperature"
    state = hass.states.get(legacy_entity.entity_id)
    assert state is not None
    assert float(state.state) == 20.5
    current_temperature_entities = [
        entity
        for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id)
        if entity.unique_id.endswith("_current_temperature")
    ]
    assert len(current_temperature_entities) == 1


async def test_options_override_initial_settings(hass: HomeAssistant) -> None:
    """Saved options take precedence over the values entered during setup."""
    entry = _config_entry("192.0.2.1")
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={CONF_MAX_ZONES: 3, CONF_UPDATE_INTERVAL: 60}
    )

    with patch("custom_components.roth_touchline.RothTouchlineHub") as hub_class:
        hub_class.return_value.get_zone_data = AsyncMock(return_value=ZONE_DATA)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert hub_class.call_args.args[3] == 3
    assert entry.runtime_data.update_interval.total_seconds() == 60


async def test_only_stale_zone_devices_can_be_removed(hass: HomeAssistant) -> None:
    """A zone device can be deleted once the controller stops reporting it."""
    entry = _config_entry("192.0.2.1")
    await _setup_entry(hass, entry)
    device_registry = dr.async_get(hass)
    active = device_registry.async_get_device_by_identifier(
        (DOMAIN, "192.0.2.1:80_G0"), entry.entry_id
    )
    stale = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "192.0.2.1:80_G5")}
    )

    assert active is not None
    assert not await async_remove_config_entry_device(hass, entry, active)
    assert await async_remove_config_entry_device(hass, entry, stale)


async def test_zone_missing_one_poll_is_protected(hass: HomeAssistant) -> None:
    """A zone that reported since loading can't be deleted after one missed poll."""
    entry = _config_entry("192.0.2.1")
    hub = await _setup_entry(hass, entry)
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, "192.0.2.1:80_G0"), entry.entry_id
    )

    hub.get_zone_data.return_value = {}
    await entry.runtime_data.async_refresh()

    assert not await async_remove_config_entry_device(hass, entry, device)


async def test_device_removal_when_not_loaded(hass: HomeAssistant) -> None:
    """Devices of an entry that never loaded can be removed without errors."""
    entry = _config_entry("192.0.2.1")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "192.0.2.1:80_G0")}
    )

    assert await async_remove_config_entry_device(hass, entry, device)
