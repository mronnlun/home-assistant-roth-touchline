"""DataUpdateCoordinator for the Roth Touchline integration."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .hub import RothTouchlineCommunicationError, RothTouchlineHub
from .xml_parser import RothTouchlineZone

_LOGGER = logging.getLogger(__name__)

type RothTouchlineConfigEntry = ConfigEntry[RothTouchlineDataUpdateCoordinator]


class RothTouchlineDataUpdateCoordinator(
    DataUpdateCoordinator[dict[str, RothTouchlineZone]]
):
    """Poll the controller and keep the latest values for every zone."""

    config_entry: RothTouchlineConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: RothTouchlineConfigEntry,
        hub: RothTouchlineHub,
        update_interval: timedelta,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=update_interval,
        )
        self.hub = hub
        # When each zone last reported values. Survives failed polls and polls
        # in which a zone is missing, so it really is the zone's "last seen".
        self.last_seen: dict[str, datetime] = {}

    async def _async_update_data(self) -> dict[str, RothTouchlineZone]:
        """Fetch the latest values for all zones."""
        try:
            zones = await self.hub.get_zone_data()
        except RothTouchlineCommunicationError as err:
            raise UpdateFailed(f"Error communicating with controller: {err}") from err

        now = dt_util.utcnow()
        for zone_id in zones:
            self.last_seen[zone_id] = now

        _LOGGER.debug("Updated temperature data for %d zones", len(zones))
        return zones
