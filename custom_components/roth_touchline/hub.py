"""HTTP client for the Roth Touchline controller."""

from __future__ import annotations

import asyncio

import aiohttp
from homeassistant.exceptions import HomeAssistantError

from .const import DEFAULT_TIMEOUT
from .xml_parser import (
    ENDPOINT_PATH,
    REQUEST_HEADERS,
    SYSTEM_STATUS_ITEM,
    RothTouchlineParseError,
    RothTouchlineXMLParser,
    RothTouchlineZone,
)


class RothTouchlineCommunicationError(HomeAssistantError):
    """Raised when communication with a Roth Touchline controller fails."""


class RothTouchlineHub:
    """Read values from a Roth Touchline controller."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        max_zones: int,
    ) -> None:
        """Initialize the hub using Home Assistant's shared HTTP session."""
        self._session = session
        self._max_zones = max_zones
        self._url = f"http://{host}:{port}{ENDPOINT_PATH}"

    async def test_connection(self) -> None:
        """Check that the host answers like a Roth Touchline controller.

        Raises RothTouchlineCommunicationError otherwise.
        """
        values = await self._read_values(
            [*RothTouchlineXMLParser.get_zone_request_items(1), SYSTEM_STATUS_ITEM]
        )
        if not any(key.startswith(("G0.", "R0.")) for key in values):
            raise RothTouchlineCommunicationError(
                "Device response did not contain expected Roth Touchline values"
            )

    async def get_zone_data(self) -> dict[str, RothTouchlineZone]:
        """Read all zones in one request.

        The system status is requested too, so a controller without any
        reporting zones still returns a valid (empty) answer.
        """
        values = await self._read_values(
            [
                *RothTouchlineXMLParser.get_zone_request_items(self._max_zones),
                SYSTEM_STATUS_ITEM,
            ]
        )
        return RothTouchlineXMLParser.extract_all_zone_data(values, self._max_zones)

    async def _read_values(self, items: list[str]) -> dict[str, str]:
        """Request a set of items and return the parsed values."""
        xml_body = RothTouchlineXMLParser.create_request_xml(items)

        try:
            async with asyncio.timeout(DEFAULT_TIMEOUT):
                async with self._session.post(
                    self._url, data=xml_body, headers=REQUEST_HEADERS
                ) as response:
                    response.raise_for_status()
                    response_text = await response.text()
        except TimeoutError as err:
            raise RothTouchlineCommunicationError(
                "Timed out communicating with the controller"
            ) from err
        except aiohttp.ClientError as err:
            raise RothTouchlineCommunicationError(
                "Unable to communicate with the controller"
            ) from err

        try:
            return RothTouchlineXMLParser.parse_values_response(response_text)
        except RothTouchlineParseError as err:
            raise RothTouchlineCommunicationError(str(err)) from err
