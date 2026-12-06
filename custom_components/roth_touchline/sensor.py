"""Sensor platform for the Roth Touchline integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import RothTouchlineConfigEntry, RothTouchlineDataUpdateCoordinator
from .xml_parser import RothTouchlineZone

# Each key is also the name of the RothTouchlineZone attribute holding the value.
TEMPERATURE_SENSORS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="current_temperature",
        translation_key="current_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="target_temperature",
        translation_key="target_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
    ),
)

LAST_SEEN_SENSOR = SensorEntityDescription(
    key="last_seen",
    translation_key="last_seen",
    device_class=SensorDeviceClass.TIMESTAMP,
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: RothTouchlineConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors for every zone, including zones that appear later."""
    coordinator = entry.runtime_data
    controller_id = entry.unique_id or entry.entry_id
    known_zones: set[str] = set()

    @callback
    def _async_add_new_zones() -> None:
        new_zones = [
            zone
            for zone in coordinator.data.values()
            if zone.zone_id not in known_zones
        ]
        if not new_zones:
            return
        known_zones.update(zone.zone_id for zone in new_zones)

        entities: list[RothTouchlineSensor] = []
        for zone in new_zones:
            entities.extend(
                RothTouchlineTemperatureSensor(coordinator, controller_id, zone, desc)
                for desc in TEMPERATURE_SENSORS
            )
            entities.append(
                RothTouchlineLastSeenSensor(
                    coordinator, controller_id, zone, LAST_SEEN_SENSOR
                )
            )
        async_add_entities(entities)

    _async_add_new_zones()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_zones))


class RothTouchlineSensor(
    CoordinatorEntity[RothTouchlineDataUpdateCoordinator], SensorEntity
):
    """Base class for a sensor that belongs to one zone."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: RothTouchlineDataUpdateCoordinator,
        controller_id: str,
        zone: RothTouchlineZone,
        description: SensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._zone_id = zone.zone_id
        self._zone_name = zone.name
        self._attr_unique_id = f"{controller_id}_{zone.zone_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{controller_id}_{zone.zone_id}")},
            name=f"Roth Touchline {zone.name}",
            manufacturer=MANUFACTURER,
            model=MODEL,
        )

    @property
    def _zone(self) -> RothTouchlineZone | None:
        """Return the zone's latest values, if the last poll included it."""
        return self.coordinator.data.get(self._zone_id)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return static zone details.

        Only values that rarely change belong here: every attribute change
        makes the recorder store a new row.
        """
        return {"zone_id": self._zone_id, "zone_name": self._zone_name}

    @callback
    def _handle_coordinator_update(self) -> None:
        """Track renames made on the controller, then write the new state."""
        if (zone := self._zone) is not None:
            self._zone_name = zone.name
        super()._handle_coordinator_update()


class RothTouchlineTemperatureSensor(RothTouchlineSensor):
    """Current or target temperature of a zone."""

    @property
    def available(self) -> bool:
        """Return True when the last poll succeeded and included this zone."""
        return super().available and self._zone is not None

    @property
    def native_value(self) -> float | None:
        """Return the temperature in degrees Celsius."""
        if (zone := self._zone) is None:
            return None
        value: float | None = getattr(zone, self.entity_description.key)
        return value


class RothTouchlineLastSeenSensor(RothTouchlineSensor):
    """When the controller last reported values for a zone.

    Stays available while the controller is unreachable so it shows how long
    the zone has been silent.
    """

    @property
    def available(self) -> bool:
        """Return True once the zone has reported at least once."""
        return self._zone_id in self.coordinator.last_seen

    @property
    def native_value(self) -> datetime | None:
        """Return when the zone last reported values."""
        return self.coordinator.last_seen.get(self._zone_id)
