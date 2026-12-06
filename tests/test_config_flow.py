"""Test the Roth Touchline config flow."""

from unittest.mock import AsyncMock, patch, sentinel

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import InvalidData
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.roth_touchline.config_flow import (
    CannotConnect,
    validate_input,
)
from custom_components.roth_touchline.const import (
    CONF_MAX_ZONES,
    CONF_UPDATE_INTERVAL,
    DEFAULT_MAX_ZONES,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
)
from custom_components.roth_touchline.hub import RothTouchlineCommunicationError

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def test_form(hass: HomeAssistant) -> None:
    """Test we get the form."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == "form"
    assert result["errors"] == {}

    with (
        patch(
            "custom_components.roth_touchline.config_flow.validate_input",
            return_value={"title": "Test Roth Touchline"},
        ),
        patch(
            "custom_components.roth_touchline.async_setup_entry",
            return_value=True,
        ) as mock_setup_entry,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "192.168.1.100",
                CONF_PORT: 80,
            },
        )
        await hass.async_block_till_done()

    assert result2["type"] == "create_entry"
    assert result2["title"] == "Test Roth Touchline"
    assert result2["data"] == {
        CONF_HOST: "192.168.1.100",
        CONF_PORT: 80,
        CONF_MAX_ZONES: DEFAULT_MAX_ZONES,
        CONF_UPDATE_INTERVAL: DEFAULT_UPDATE_INTERVAL,
    }
    assert len(mock_setup_entry.mock_calls) == 1


async def test_form_cannot_connect(hass: HomeAssistant) -> None:
    """Test we handle cannot connect error."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.roth_touchline.config_flow.validate_input",
        side_effect=CannotConnect,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "192.168.1.100",
                CONF_PORT: 80,
            },
        )

    assert result2["type"] == "form"
    assert result2["errors"] == {"base": "cannot_connect"}


async def test_form_unknown_error(hass: HomeAssistant) -> None:
    """Test we handle unknown error."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.roth_touchline.config_flow.validate_input",
        side_effect=Exception,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "192.168.1.100",
                CONF_PORT: 80,
            },
        )

    assert result2["type"] == "form"
    assert result2["errors"] == {"base": "unknown"}


async def test_validate_input_uses_shared_session(hass: HomeAssistant) -> None:
    """Config validation reuses Home Assistant's managed HTTP session."""
    data = {
        CONF_HOST: "192.168.1.100",
        CONF_PORT: 80,
        CONF_MAX_ZONES: DEFAULT_MAX_ZONES,
        CONF_UPDATE_INTERVAL: DEFAULT_UPDATE_INTERVAL,
    }

    with (
        patch(
            "custom_components.roth_touchline.config_flow.async_get_clientsession",
            return_value=sentinel.session,
        ),
        patch(
            "custom_components.roth_touchline.config_flow.RothTouchlineHub"
        ) as hub_class,
    ):
        hub_class.return_value.test_connection = AsyncMock(return_value=None)

        await validate_input(hass, data)

    hub_class.assert_called_once_with(
        sentinel.session,
        "192.168.1.100",
        80,
        DEFAULT_MAX_ZONES,
    )


async def test_form_validates_real_http_response(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """The config flow validates a Roth Touchline response over HTTP."""
    aioclient_mock.post(
        "http://192.168.1.100:80/cgi-bin/ILRReadValues.cgi",
        text=(
            "<body><i><n>G0.RaumTemp</n><v>2050</v></i>"
            "<i><n>R0.SystemStatus</n><v>1</v></i></body>"
        ),
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch("custom_components.roth_touchline.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "192.168.1.100",
                CONF_PORT: 80,
                CONF_MAX_ZONES: DEFAULT_MAX_ZONES,
                CONF_UPDATE_INTERVAL: DEFAULT_UPDATE_INTERVAL,
            },
        )

    assert result["type"] == "create_entry"
    assert aioclient_mock.call_count == 1


async def test_already_configured_aborts_before_connecting(hass: HomeAssistant) -> None:
    """A controller that is already set up is rejected without contacting it."""
    MockConfigEntry(domain=DOMAIN, unique_id="192.168.1.100:80", version=2).add_to_hass(
        hass
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.roth_touchline.config_flow.validate_input"
    ) as validate:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: " 192.168.1.100 ", CONF_PORT: 80}
        )

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    validate.assert_not_called()


async def test_host_is_stripped(hass: HomeAssistant) -> None:
    """Surrounding whitespace is removed before the host is stored."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with (
        patch(
            "custom_components.roth_touchline.config_flow.validate_input",
            return_value={"title": "Roth Touchline (192.168.1.100)"},
        ),
        patch("custom_components.roth_touchline.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "  192.168.1.100 ", CONF_PORT: 80}
        )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_HOST] == "192.168.1.100"
    assert result["result"].unique_id == "192.168.1.100:80"


async def test_validate_input_reports_communication_errors(
    hass: HomeAssistant,
) -> None:
    """Controller communication failures become a cannot_connect error."""
    data = {
        CONF_HOST: "192.168.1.100",
        CONF_PORT: 80,
        CONF_MAX_ZONES: DEFAULT_MAX_ZONES,
        CONF_UPDATE_INTERVAL: DEFAULT_UPDATE_INTERVAL,
    }

    with patch(
        "custom_components.roth_touchline.config_flow.RothTouchlineHub"
    ) as hub_class:
        hub_class.return_value.test_connection = AsyncMock(
            side_effect=RothTouchlineCommunicationError("offline")
        )
        with pytest.raises(CannotConnect):
            await validate_input(hass, data)


async def test_form_rejects_http_error(hass: HomeAssistant, aioclient_mock) -> None:
    """A host that answers with an HTTP error is reported as cannot_connect."""
    aioclient_mock.post("http://192.168.1.100:80/cgi-bin/ILRReadValues.cgi", status=500)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.168.1.100", CONF_PORT: 80}
    )

    assert result["type"] == "form"
    assert result["errors"] == {"base": "cannot_connect"}


def _entry(host: str = "192.168.1.100", **options: int) -> MockConfigEntry:
    """Create a set-up controller entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"Roth Touchline ({host})",
        unique_id=f"{host}:80",
        version=2,
        data={
            CONF_HOST: host,
            CONF_PORT: 80,
            CONF_MAX_ZONES: DEFAULT_MAX_ZONES,
            CONF_UPDATE_INTERVAL: DEFAULT_UPDATE_INTERVAL,
        },
        options=options,
    )


async def test_options_flow(hass: HomeAssistant) -> None:
    """Polling settings can be changed after setup and default to current ones."""
    entry = _entry(**{CONF_UPDATE_INTERVAL: 120})
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    suggested = {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
    }
    assert suggested == {
        CONF_MAX_ZONES: DEFAULT_MAX_ZONES,
        CONF_UPDATE_INTERVAL: 120,
    }

    with patch("custom_components.roth_touchline.RothTouchlineHub") as hub_class:
        hub_class.return_value.get_zone_data = AsyncMock(return_value={})
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_MAX_ZONES: 4, CONF_UPDATE_INTERVAL: 600}
        )
        await hass.async_block_till_done()

    assert result["type"] == "create_entry"
    assert entry.options == {CONF_MAX_ZONES: 4, CONF_UPDATE_INTERVAL: 600}


async def test_options_reload_running_entry(hass: HomeAssistant) -> None:
    """Saving options reloads a running entry, which then uses the new values."""
    entry = _entry()
    entry.add_to_hass(hass)
    with patch("custom_components.roth_touchline.RothTouchlineHub") as hub_class:
        hub_class.return_value.get_zone_data = AsyncMock(return_value={})
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        original = entry.runtime_data
        assert hub_class.call_args.args[3] == DEFAULT_MAX_ZONES

        result = await hass.config_entries.options.async_init(entry.entry_id)
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_MAX_ZONES: 4, CONF_UPDATE_INTERVAL: 600}
        )
        await hass.async_block_till_done()

    assert entry.state is config_entries.ConfigEntryState.LOADED
    assert entry.runtime_data is not original
    assert entry.runtime_data.update_interval.total_seconds() == 600
    assert hub_class.call_args.args[3] == 4


async def test_options_flow_rejects_out_of_range(hass: HomeAssistant) -> None:
    """Out-of-range polling settings are rejected by the schema."""
    entry = _entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_MAX_ZONES: 4, CONF_UPDATE_INTERVAL: 5}
        )


async def test_reconfigure_changes_address_and_keeps_identity(
    hass: HomeAssistant,
) -> None:
    """A new controller address is stored without changing the unique ID."""
    entry = _entry()
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"

    with (
        patch(
            "custom_components.roth_touchline.config_flow.validate_input",
            return_value={"title": "Roth Touchline (192.168.1.200)"},
        ) as validate,
        patch("custom_components.roth_touchline.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: " 192.168.1.200", CONF_PORT: 8080}
        )
        await hass.async_block_till_done()

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "192.168.1.200"
    assert entry.data[CONF_PORT] == 8080
    assert entry.data[CONF_UPDATE_INTERVAL] == DEFAULT_UPDATE_INTERVAL
    assert entry.unique_id == "192.168.1.100:80"
    assert entry.title == "Roth Touchline (192.168.1.200)"
    assert validate.call_args.args[1][CONF_MAX_ZONES] == DEFAULT_MAX_ZONES


async def test_reconfigure_cannot_connect(hass: HomeAssistant) -> None:
    """An unreachable new address keeps the form open with an error."""
    entry = _entry()
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)

    with patch(
        "custom_components.roth_touchline.config_flow.validate_input",
        side_effect=CannotConnect,
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.200", CONF_PORT: 80}
        )

    assert result["type"] == "form"
    assert result["errors"] == {"base": "cannot_connect"}
    assert entry.data[CONF_HOST] == "192.168.1.100"


async def test_reconfigure_to_other_controller_aborts(hass: HomeAssistant) -> None:
    """The address of another configured controller cannot be reused."""
    entry = _entry()
    entry.add_to_hass(hass)
    _entry("192.168.1.101").add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)

    with patch(
        "custom_components.roth_touchline.config_flow.validate_input"
    ) as validate:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.101", CONF_PORT: 80}
        )

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    validate.assert_not_called()


async def test_user_flow_rejects_address_of_reconfigured_entry(
    hass: HomeAssistant,
) -> None:
    """An address taken over by a reconfigured entry can't be added again."""
    moved = _entry()  # unique ID 192.168.1.100:80 ...
    moved.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        moved, data={**moved.data, CONF_HOST: "192.168.1.200"}
    )  # ... but now polls 192.168.1.200
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.roth_touchline.config_flow.validate_input"
    ) as validate:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.200", CONF_PORT: 80}
        )

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    validate.assert_not_called()


async def test_reconfigure_to_vacated_address(hass: HomeAssistant) -> None:
    """An address another entry moved away from can be reused."""
    moved = _entry()
    moved.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        moved, data={**moved.data, CONF_HOST: "192.168.1.200"}
    )
    other = _entry("192.168.1.101")
    other.add_to_hass(hass)
    result = await other.start_reconfigure_flow(hass)

    with (
        patch(
            "custom_components.roth_touchline.config_flow.validate_input",
            return_value={"title": "Roth Touchline (192.168.1.100)"},
        ),
        patch("custom_components.roth_touchline.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.100", CONF_PORT: 80}
        )
        await hass.async_block_till_done()

    assert result["reason"] == "reconfigure_successful"
    assert other.data[CONF_HOST] == "192.168.1.100"
    assert other.unique_id == "192.168.1.101:80"
