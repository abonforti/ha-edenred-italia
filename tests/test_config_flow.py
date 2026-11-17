"""Tests for the config flow."""

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.edenred_it.const import CONF_REFRESH_TOKEN, DOMAIN

from .conftest import mock_entry, mock_portal


async def _start(hass: HomeAssistant, token: str = "pasted-token"):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REFRESH_TOKEN: token}
    )


async def test_user_flow_stores_rotated_token(hass, aioclient_mock):
    """The entry holds the rotated token and the beneficiary id."""
    mock_portal(aioclient_mock)
    result = await _start(hass)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Edenred Ticket Restaurant"
    assert result["data"] == {CONF_REFRESH_TOKEN: "new-token"}
    assert result["result"].unique_id == "12345"


async def test_user_flow_invalid_auth(hass, aioclient_mock):
    """invalid_grant is reported as invalid_auth."""
    mock_portal(aioclient_mock, token_status=400)
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass, aioclient_mock):
    """A blocked portal is reported as cannot_connect."""
    mock_portal(aioclient_mock, portal_ok=False)
    result = await _start(hass)
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_already_configured(hass, aioclient_mock):
    """The same beneficiary cannot be added twice."""
    mock_entry().add_to_hass(hass)
    mock_portal(aioclient_mock)
    result = await _start(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_flow(hass, aioclient_mock):
    """Reauth updates the token and reloads the entry."""
    entry = mock_entry()
    entry.add_to_hass(hass)
    mock_portal(aioclient_mock)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REFRESH_TOKEN: "pasted-token"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_REFRESH_TOKEN] == "new-token"


async def test_reauth_wrong_account(hass, aioclient_mock):
    """Reauth with a token of another account is refused."""
    entry = mock_entry()
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, unique_id="99999")
    mock_portal(aioclient_mock)
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REFRESH_TOKEN: "pasted-token"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
