"""Config flow for the Roth Touchline integration."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import probatio

from .const import (
    CONF_MAX_ZONES,
    CONF_UPDATE_INTERVAL,
    CONFIG_ENTRY_VERSION,
    DEFAULT_MAX_ZONES,
    DEFAULT_PORT,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    MAX_UPDATE_INTERVAL,
    MAX_ZONES,
    MIN_UPDATE_INTERVAL,
    MIN_ZONES,
    controller_unique_id,
)
from .hub import RothTouchlineCommunicationError, RothTouchlineHub

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): str,
        probatio.Optional(CONF_PORT, default=DEFAULT_PORT): probatio.All(
            int, probatio.Range(min=1, max=65535)
        ),
        probatio.Optional(CONF_MAX_ZONES, default=DEFAULT_MAX_ZONES): probatio.All(
            int, probatio.Range(min=MIN_ZONES, max=MAX_ZONES)
        ),
        probatio.Optional(
            CONF_UPDATE_INTERVAL, default=DEFAULT_UPDATE_INTERVAL
        ): probatio.All(
            int, probatio.Range(min=MIN_UPDATE_INTERVAL, max=MAX_UPDATE_INTERVAL)
        ),
    }
)


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Check that the host answers like a Roth Touchline controller.

    Raises CannotConnect when it does not. Returns the entry title.
    """
    hub = RothTouchlineHub(
        async_get_clientsession(hass),
        data[CONF_HOST],
        data[CONF_PORT],
        data[CONF_MAX_ZONES],
    )
    try:
        await hub.test_connection()
    except RothTouchlineCommunicationError as err:
        _LOGGER.debug("Unable to connect to %s: %s", data[CONF_HOST], err)
        raise CannotConnect from err

    return {"title": f"Roth Touchline ({data[CONF_HOST]})"}


class RothTouchlineConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Roth Touchline."""

    VERSION = CONFIG_ENTRY_VERSION

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the controller address and polling settings."""
        errors: dict[str, str] = {}

        if user_input is not None:
            user_input = {**user_input, CONF_HOST: user_input[CONF_HOST].strip()}
            await self.async_set_unique_id(
                controller_unique_id(user_input[CONF_HOST], user_input[CONF_PORT])
            )
            self._abort_if_unique_id_configured()

            try:
                info = await validate_input(self.hass, user_input)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(title=info["title"], data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA, user_input
            ),
            errors=errors,
        )
