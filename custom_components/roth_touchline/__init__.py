"""The Roth Touchline integration."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_MAX_ZONES,
    CONF_UPDATE_INTERVAL,
    CONFIG_ENTRY_VERSION,
    DEFAULT_PORT,
    DOMAIN,
    controller_unique_id,
    entry_setting,
)
from .coordinator import RothTouchlineConfigEntry, RothTouchlineDataUpdateCoordinator
from .hub import RothTouchlineHub

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(
    hass: HomeAssistant, entry: RothTouchlineConfigEntry
) -> bool:
    """Set up Roth Touchline from a config entry."""
    hub = RothTouchlineHub(
        async_get_clientsession(hass),
        entry.data[CONF_HOST].strip(),
        entry.data.get(CONF_PORT, DEFAULT_PORT),
        entry_setting(entry, CONF_MAX_ZONES),
    )
    coordinator = RothTouchlineDataUpdateCoordinator(
        hass,
        entry,
        hub,
        timedelta(seconds=entry_setting(entry, CONF_UPDATE_INTERVAL)),
    )
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: RothTouchlineConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant,  # pylint: disable=unused-argument
    entry: RothTouchlineConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Allow deleting a zone device the controller hasn't reported since loading.

    Zones that reported at any time since the entry was loaded are protected,
    even if they missed the latest poll: the sensor platform would not recreate
    their entities until the next reload.
    """
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is None:
        # Not loaded: any zone still reported gets its device back on setup.
        return True
    controller_id = entry.unique_id or entry.entry_id
    reported = {
        (DOMAIN, f"{controller_id}_{zone_id}") for zone_id in coordinator.last_seen
    }
    return not device_entry.identifiers & reported


async def async_migrate_entry(
    hass: HomeAssistant, entry: RothTouchlineConfigEntry
) -> bool:
    """Migrate an older config entry to the current version."""
    if entry.version > CONFIG_ENTRY_VERSION:
        # Entry was created by a newer release; refuse instead of guessing.
        return False

    if entry.version == 1:
        _migrate_v1_identifiers(hass, entry)

    return True


def _migrate_v1_identifiers(
    hass: HomeAssistant, entry: RothTouchlineConfigEntry
) -> None:
    """Prefix version 1 entity and device identifiers with the controller identity.

    Version 1 identifiers only contained the zone (``G0``), which collided when
    more than one controller was configured.
    """
    controller_id = controller_unique_id(
        entry.data[CONF_HOST], entry.data.get(CONF_PORT, DEFAULT_PORT)
    )

    entity_registry = er.async_get(hass)
    legacy_prefix = f"{DOMAIN}_"
    for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        if entity.platform != DOMAIN or not entity.unique_id.startswith(legacy_prefix):
            continue
        zone_id, separator, sensor_type = entity.unique_id.removeprefix(
            legacy_prefix
        ).partition("_")
        if separator and zone_id.startswith("G"):
            entity_registry.async_update_entity(
                entity.entity_id,
                new_unique_id=f"{controller_id}_{zone_id}_{sensor_type}",
            )

    device_registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        legacy_identifiers = {
            identifier
            for identifier in device.identifiers
            if identifier[0] == DOMAIN and identifier[1].startswith("G")
        }
        if not legacy_identifiers:
            continue
        new_identifiers = set(device.identifiers) - legacy_identifiers
        new_identifiers.update(
            (DOMAIN, f"{controller_id}_{zone_id}") for _, zone_id in legacy_identifiers
        )
        device_registry.async_update_device(device.id, new_identifiers=new_identifiers)

    hass.config_entries.async_update_entry(
        entry, unique_id=controller_id, version=CONFIG_ENTRY_VERSION
    )
    _LOGGER.debug("Migrated config entry %s to version 2", entry.entry_id)
