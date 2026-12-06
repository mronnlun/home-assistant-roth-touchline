"""Tests for Roth Touchline sensors."""

from datetime import timedelta
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    CONF_HOST,
    CONF_PORT,
    STATE_UNAVAILABLE,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.roth_touchline.const import (
    CONF_MAX_ZONES,
    CONF_UPDATE_INTERVAL,
    DOMAIN,
)
from custom_components.roth_touchline.hub import RothTouchlineCommunicationError
from custom_components.roth_touchline.xml_parser import RothTouchlineZone

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

LIVING_ROOM = RothTouchlineZone(
    zone_id="G0",
    name="Living room",
    current_temperature=20.5,
    target_temperature=21.0,
)
BEDROOM = RothTouchlineZone(
    zone_id="G1",
    name="Bedroom",
    current_temperature=18.25,
    target_temperature=19.0,
)

CURRENT = "sensor.roth_touchline_living_room_current_temperature"
TARGET = "sensor.roth_touchline_living_room_target_temperature"
LAST_SEEN = "sensor.roth_touchline_living_room_last_seen"
UPDATE_INTERVAL = timedelta(seconds=300)


@pytest.fixture(name="hub")
def hub_fixture() -> AsyncMock:
    """Patch the controller client used by the integration."""
    with patch("custom_components.roth_touchline.RothTouchlineHub") as hub_class:
        hub = hub_class.return_value
        hub.get_zone_data = AsyncMock(return_value={"G0": LIVING_ROOM})
        yield hub


@pytest.fixture(name="entry")
async def entry_fixture(
    hass: HomeAssistant,
    enable_custom_integrations: None,  # pylint: disable=unused-argument
    hub: AsyncMock,  # pylint: disable=unused-argument
) -> MockConfigEntry:
    """Set up one controller with the patched hub."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HOST: "192.0.2.1",
            CONF_PORT: 80,
            CONF_MAX_ZONES: 10,
            CONF_UPDATE_INTERVAL: int(UPDATE_INTERVAL.total_seconds()),
        },
        unique_id="192.0.2.1:80",
        version=2,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Advance time to the next scheduled refresh."""
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


@pytest.mark.usefixtures("entry")
async def test_sensor_states(hass: HomeAssistant) -> None:
    """Temperatures and the last-seen time are exposed with proper metadata."""
    current = hass.states.get(CURRENT)
    assert current is not None
    assert float(current.state) == 20.5
    assert current.attributes[ATTR_UNIT_OF_MEASUREMENT] == UnitOfTemperature.CELSIUS
    assert current.attributes["device_class"] == "temperature"
    assert current.attributes["state_class"] == "measurement"
    assert current.attributes["zone_id"] == "G0"
    assert current.attributes["zone_name"] == "Living room"
    assert current.attributes["friendly_name"] == (
        "Roth Touchline Living room Current temperature"
    )

    target = hass.states.get(TARGET)
    assert target is not None
    assert float(target.state) == 21.0

    last_seen = hass.states.get(LAST_SEEN)
    assert last_seen is not None
    assert last_seen.attributes["device_class"] == "timestamp"
    assert dt_util.parse_datetime(last_seen.state) is not None


async def test_device_is_named_after_zone(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Each zone is a device named after the room configured on the controller."""
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, f"{entry.unique_id}_G0"), entry.entry_id
    )
    assert device is not None
    assert device.name == "Roth Touchline Living room"
    assert device.manufacturer == "Roth"


@pytest.mark.usefixtures("entry")
async def test_unchanged_temperature_keeps_state_object(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A poll that returns the same value doesn't create a new recorder row."""
    before = hass.states.get(CURRENT)
    assert before is not None
    reported_before = before.last_reported

    await _poll(hass, freezer)

    # Home Assistant only refreshes last_reported in place when neither the
    # state nor any attribute changed; any change creates a new State object.
    after = hass.states.get(CURRENT)
    assert after is before
    assert after.last_reported > reported_before
    assert "last_updated" not in after.attributes


@pytest.mark.usefixtures("entry")
async def test_controller_offline(
    hass: HomeAssistant, hub: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    """Temperatures go unavailable while last seen keeps the last contact time."""
    last_contact = hass.states.get(LAST_SEEN).state

    hub.get_zone_data.side_effect = RothTouchlineCommunicationError("offline")
    await _poll(hass, freezer)

    assert hass.states.get(CURRENT).state == STATE_UNAVAILABLE
    assert hass.states.get(TARGET).state == STATE_UNAVAILABLE
    assert hass.states.get(LAST_SEEN).state == last_contact

    hub.get_zone_data.side_effect = None
    await _poll(hass, freezer)

    assert float(hass.states.get(CURRENT).state) == 20.5
    assert hass.states.get(LAST_SEEN).state != last_contact


@pytest.mark.usefixtures("entry")
async def test_zone_missing_from_poll(
    hass: HomeAssistant, hub: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    """A zone that stops reporting goes unavailable; its last seen stays put."""
    last_contact = hass.states.get(LAST_SEEN).state

    hub.get_zone_data.return_value = {"G1": BEDROOM}
    await _poll(hass, freezer)

    assert hass.states.get(CURRENT).state == STATE_UNAVAILABLE
    assert hass.states.get(LAST_SEEN).state == last_contact


@pytest.mark.usefixtures("entry")
async def test_new_zone_is_added(
    hass: HomeAssistant, hub: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    """A zone that first reports after setup gets its sensors without a reload."""
    assert hass.states.get("sensor.roth_touchline_bedroom_current_temperature") is None

    hub.get_zone_data.return_value = {"G0": LIVING_ROOM, "G1": BEDROOM}
    await _poll(hass, freezer)

    bedroom = hass.states.get("sensor.roth_touchline_bedroom_current_temperature")
    assert bedroom is not None
    assert float(bedroom.state) == 18.25


async def test_zone_rename_updates_device(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hub: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Renaming a room on the controller renames its device and attribute."""
    hub.get_zone_data.return_value = {
        "G0": RothTouchlineZone(
            zone_id="G0",
            name="Lounge",
            current_temperature=20.5,
            target_temperature=21.0,
        )
    }
    await _poll(hass, freezer)

    state = hass.states.get(CURRENT)
    assert state.attributes["zone_name"] == "Lounge"
    assert state.attributes["friendly_name"] == (
        "Roth Touchline Lounge Current temperature"
    )
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, f"{entry.unique_id}_G0"), entry.entry_id
    )
    assert device.name == "Roth Touchline Lounge"
    # Entity IDs are not renamed.
    assert hass.states.get(CURRENT) is not None


async def test_zone_rename_keeps_user_device_name(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hub: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A device name chosen by the user wins over a rename on the controller."""
    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, f"{entry.unique_id}_G0"), entry.entry_id
    )
    device_registry.async_update_device(device.id, name_by_user="Den")

    hub.get_zone_data.return_value = {
        "G0": RothTouchlineZone("G0", "Lounge", 20.5, 21.0)
    }
    await _poll(hass, freezer)

    assert hass.states.get(CURRENT).attributes["friendly_name"] == (
        "Den Current temperature"
    )


async def test_controller_without_zones(
    hass: HomeAssistant,
    enable_custom_integrations: None,  # pylint: disable=unused-argument
    hub: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A controller without reporting zones loads; zones are added once they appear."""
    hub.get_zone_data.return_value = {}
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: "192.0.2.1", CONF_PORT: 80},
        unique_id="192.0.2.1:80",
        version=2,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.async_entity_ids("sensor") == []

    hub.get_zone_data.return_value = {"G0": LIVING_ROOM}
    await _poll(hass, freezer)

    assert float(hass.states.get(CURRENT).state) == 20.5
