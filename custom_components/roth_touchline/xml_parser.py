"""Roth Touchline controller protocol: request building and response parsing.

This module deliberately has no Home Assistant imports so the standalone
``tester.py`` script can load it without Home Assistant installed.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import xml.etree.ElementTree as ET

_LOGGER = logging.getLogger(__name__)

ENDPOINT_PATH = "/cgi-bin/ILRReadValues.cgi"

# The controller's embedded web server expects the headers its own
# SpiderControl client sends.
REQUEST_HEADERS: dict[str, str] = {
    "Accept-Language": "*",
    "Content-Type": "text/xml",
    "User-Agent": "SpiderControl/1.0 (iniNet-Solutions GmbH)",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Accept": "text/html, image/gif, image/jpeg, *; q=.2, */*; q=.2",
}

# Items read for every zone. Temperatures are reported in hundredths of a degree.
CURRENT_TEMPERATURE_ITEM = "RaumTemp"
TARGET_TEMPERATURE_ITEM = "SollTemp"
NAME_ITEM = "name"
ZONE_ITEMS = (CURRENT_TEMPERATURE_ITEM, TARGET_TEMPERATURE_ITEM, NAME_ITEM)

# Controller-level item used to recognise a Touchline response during setup.
SYSTEM_STATUS_ITEM = "R0.SystemStatus"


class RothTouchlineParseError(Exception):
    """Raised when a Roth Touchline response cannot be parsed."""


@dataclass(frozen=True, slots=True)
class RothTouchlineZone:
    """Values reported by the controller for one zone (room thermostat)."""

    zone_id: str
    name: str
    current_temperature: float | None
    target_temperature: float | None


class RothTouchlineXMLParser:
    """Build requests for and parse responses from ILRReadValues.cgi."""

    @staticmethod
    def create_request_xml(items: list[str]) -> str:
        """Create the XML request body that asks for the given items."""
        root = ET.Element("body")
        item_list = ET.SubElement(root, "item_list")
        for item in items:
            ET.SubElement(ET.SubElement(item_list, "i"), "n").text = item
        return ET.tostring(root, encoding="unicode")

    @staticmethod
    def get_zone_request_items(max_zones: int) -> list[str]:
        """Return the items to request for zones G0 to G(max_zones - 1)."""
        return [
            f"G{zone_num}.{item}"
            for zone_num in range(max_zones)
            for item in ZONE_ITEMS
        ]

    @staticmethod
    def parse_values_response(response_text: str) -> dict[str, str]:
        """Parse an ILRReadValues.cgi response into an item -> value mapping.

        Both the short (``<i><n/><v/></i>``) and long
        (``<item><name/><value/></item>``) element names are accepted.
        """
        response_text = response_text.strip()
        if not response_text:
            raise RothTouchlineParseError("Device returned an empty response")

        _LOGGER.debug("Parsing XML response: %s", response_text[:500])
        try:
            root = ET.fromstring(response_text)
        except ET.ParseError as err:
            raise RothTouchlineParseError("Device returned malformed XML") from err

        values: dict[str, str] = {}
        for item in root.findall(".//item") or root.findall(".//i"):
            name_elem = item.find("name")
            if name_elem is None:
                name_elem = item.find("n")
            value_elem = item.find("value")
            if value_elem is None:
                value_elem = item.find("v")
            if name_elem is None or value_elem is None:
                continue
            if name_elem.text is not None and value_elem.text is not None:
                values[name_elem.text] = value_elem.text

        if not values:
            raise RothTouchlineParseError(
                "Device response did not contain Roth Touchline values"
            )
        return values

    @staticmethod
    def extract_all_zone_data(
        values: dict[str, str], max_zones: int
    ) -> dict[str, RothTouchlineZone]:
        """Return every zone that reported at least one value, keyed by zone id."""
        zones: dict[str, RothTouchlineZone] = {}
        for zone_num in range(max_zones):
            zone_id = f"G{zone_num}"
            prefix = f"{zone_id}."
            if not any(f"{prefix}{item}" in values for item in ZONE_ITEMS):
                continue
            zones[zone_id] = RothTouchlineZone(
                zone_id=zone_id,
                name=values.get(f"{prefix}{NAME_ITEM}") or f"Zone {zone_id}",
                current_temperature=_parse_temperature(
                    values.get(f"{prefix}{CURRENT_TEMPERATURE_ITEM}"), zone_id
                ),
                target_temperature=_parse_temperature(
                    values.get(f"{prefix}{TARGET_TEMPERATURE_ITEM}"), zone_id
                ),
            )
        return zones


def _parse_temperature(value: str | None, zone_id: str) -> float | None:
    """Convert a controller temperature from hundredths of a degree Celsius."""
    if value is None:
        return None
    try:
        return float(value) / 100.0
    except ValueError:
        _LOGGER.warning("Invalid temperature for %s: %s", zone_id, value)
        return None
