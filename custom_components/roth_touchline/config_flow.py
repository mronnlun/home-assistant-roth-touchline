"""Config flow for the Roth Touchline integration."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, callback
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
    entry_setting,
)
from .hub import RothTouchlineCommunicationError, RothTouchlineHub

_LOGGER = logging.getLogger(__name__)

CONNECTION_FIELDS = {
    probatio.Required(CONF_HOST): str,
    probatio.Optional(CONF_PORT, default=DEFAULT_PORT): probatio.All(
        int, probatio.Range(min=1, max=65535)
    ),
}
POLLING_FIELDS = {
    probatio.Required(CONF_MAX_ZONES, default=DEFAULT_MAX_ZONES): probatio.All(
        int, probatio.Range(min=MIN_ZONES, max=MAX_ZONES)
    ),
    probatio.Required(
        CONF_UPDATE_INTERVAL, default=DEFAULT_UPDATE_INTERVAL
    ): probatio.All(
        int, probatio.Range(min=MIN_UPDATE_INTERVAL, max=MAX_UPDATE_INTERVAL)
    ),
}
STEP_USER_DATA_SCHEMA = probatio.Schema({**CONNECTION_FIELDS, **POLLING_FIELDS})
STEP_RECONFIGURE_DATA_SCHEMA = probatio.Schema(CONNECTION_FIELDS)
OPTIONS_SCHEMA = probatio.Schema(POLLING_FIELDS)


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
        data.get(CONF_MAX_ZONES, DEFAULT_MAX_ZONES),
    )
    try:
        await hub.test_connection()
    except RothTouchlineCommunicationError as err:
        _LOGGER.debug("Unable to connect to %s: %s", data[CONF_HOST], err)
        raise CannotConnect from err

    return {"title": f"Roth Touchline ({data[CONF_HOST]})"}


async def _async_validate(
    hass: HomeAssistant, data: dict[str, Any], errors: dict[str, str]
) -> dict[str, Any] | None:
    """Run validate_input and translate failures into form errors."""
    try:
        return await validate_input(hass, data)
    except CannotConnect:
        errors["base"] = "cannot_connect"
    except Exception:  # pylint: disable=broad-except
        _LOGGER.exception("Unexpected exception")
        errors["base"] = "unknown"
    return None


def _strip_host(user_input: dict[str, Any]) -> dict[str, Any]:
    """Return the input with surrounding whitespace removed from the host."""
    return {**user_input, CONF_HOST: user_input[CONF_HOST].strip()}


class RothTouchlineConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Roth Touchline."""

    VERSION = CONFIG_ENTRY_VERSION

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> RothTouchlineOptionsFlow:
        """Return the options flow handler."""
        return RothTouchlineOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the controller address and polling settings."""
        errors: dict[str, str] = {}

        if user_input is not None:
            user_input = _strip_host(user_input)
            await self.async_set_unique_id(
                controller_unique_id(user_input[CONF_HOST], user_input[CONF_PORT])
            )
            self._abort_if_unique_id_configured()
            # A reconfigured entry keeps its original unique ID, so also compare
            # against the addresses entries currently use.
            if self._address_in_use(user_input):
                return self.async_abort(reason="already_configured")

            if info := await _async_validate(self.hass, user_input, errors):
                return self.async_create_entry(title=info["title"], data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA, user_input
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address of a controller, e.g. after its IP address changed.

        The entry's unique ID is deliberately kept: entity and device IDs are
        derived from it, so keeping it preserves history and entity IDs.
        """
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            user_input = _strip_host(user_input)
            if self._address_in_use(user_input, exclude=entry):
                return self.async_abort(reason="already_configured")

            validation_input = {
                **user_input,
                CONF_MAX_ZONES: entry_setting(entry, CONF_MAX_ZONES),
            }
            if info := await _async_validate(self.hass, validation_input, errors):
                # Check again: another flow may have claimed the address while
                # this one waited for the controller.
                if self._address_in_use(user_input, exclude=entry):
                    return self.async_abort(reason="already_configured")
                return self.async_update_reload_and_abort(
                    entry, title=info["title"], data_updates=user_input
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                STEP_RECONFIGURE_DATA_SCHEMA, user_input or entry.data
            ),
            errors=errors,
        )

    @callback
    def _address_in_use(
        self, user_input: dict[str, Any], exclude: ConfigEntry | None = None
    ) -> bool:
        """Return True if another entry currently polls this host and port."""
        address = controller_unique_id(user_input[CONF_HOST], user_input[CONF_PORT])
        return any(
            controller_unique_id(
                other.data[CONF_HOST], other.data.get(CONF_PORT, DEFAULT_PORT)
            )
            == address
            for other in self._async_current_entries(include_ignore=False)
            if other is not exclude and CONF_HOST in other.data
        )


class RothTouchlineOptionsFlow(OptionsFlowWithReload):
    """Change polling settings; the entry reloads when they are saved."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the polling settings."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current = {
            key: entry_setting(self.config_entry, key)
            for key in (CONF_MAX_ZONES, CONF_UPDATE_INTERVAL)
        }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(OPTIONS_SCHEMA, current),
        )
