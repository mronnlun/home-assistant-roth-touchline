"""Constants for the Roth Touchline integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

DOMAIN = "roth_touchline"

# Bump together with a migration step in async_migrate_entry
CONFIG_ENTRY_VERSION = 2

# Configuration
CONF_UPDATE_INTERVAL = "update_interval"
CONF_MAX_ZONES = "max_zones"
DEFAULT_UPDATE_INTERVAL = 300  # 5 minutes
MIN_UPDATE_INTERVAL = 30
MAX_UPDATE_INTERVAL = 3600
DEFAULT_MAX_ZONES = 10
MIN_ZONES = 1
MAX_ZONES = 20
DEFAULT_PORT = 80

# Controller request timeout in seconds
DEFAULT_TIMEOUT = 10

# Device information
MANUFACTURER = "Roth"
MODEL = "Touchline"


def controller_unique_id(host: str, port: int) -> str:
    """Return the config entry unique ID that identifies one controller."""
    return f"{host.strip().lower()}:{port}"


_SETTING_DEFAULTS: dict[str, Any] = {
    CONF_MAX_ZONES: DEFAULT_MAX_ZONES,
    CONF_UPDATE_INTERVAL: DEFAULT_UPDATE_INTERVAL,
}


def entry_setting(entry: ConfigEntry, key: str) -> Any:
    """Return a polling setting: options override the values from initial setup."""
    return entry.options.get(key, entry.data.get(key, _SETTING_DEFAULTS[key]))
