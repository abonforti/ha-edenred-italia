"""Tests for the update cycle."""

from homeassistant.config_entries import ConfigEntryState

from custom_components.edenred_it.const import CONF_REFRESH_TOKEN, DOMAIN

from .conftest import mock_entry, mock_portal


async def _setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_token_persisted_before_portal(hass, aioclient_mock):
    """A portal failure must not lose the rotated token."""
    entry = mock_entry()
    mock_portal(aioclient_mock, portal_ok=False)
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.data[CONF_REFRESH_TOKEN] == "new-token"


async def test_auth_error_starts_reauth(hass, aioclient_mock):
    """invalid_grant triggers a reauth flow."""
    entry = mock_entry()
    mock_portal(aioclient_mock, token_status=400)
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    assert entry.data[CONF_REFRESH_TOKEN] == "old-token"


async def test_empty_session_object_is_retried(hass, aioclient_mock):
    """An empty session object right after the handoff is retried."""
    entry = mock_entry()
    state = mock_portal(
        aioclient_mock, sessions=["session_empty", "session_empty", "session_cloud"]
    )
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert state["session_calls"] == 3


async def test_session_object_never_ready(hass, aioclient_mock):
    """After 4 empty answers the update fails."""
    entry = mock_entry()
    state = mock_portal(aioclient_mock, sessions=["session_empty"])
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert state["session_calls"] == 4
