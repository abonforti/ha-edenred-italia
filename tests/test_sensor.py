"""Tests for the sensors."""

from homeassistant.config_entries import ConfigEntryState

from .conftest import mock_entry, mock_portal


async def test_sensor_states(hass, aioclient_mock, freezer):
    """Sensors reflect balance (summed over cards) and movements."""
    freezer.move_to("2026-11-17 12:00:00+01:00")
    entry = mock_entry()
    entry.add_to_hass(hass)
    mock_portal(
        aioclient_mock,
        sessions=["session_tessera_cloud"],
        balances={"CARD-TESS": "balance_zero", "CARD-CLOUD": "balance_vouchers"},
    )
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    def state(key):
        return hass.states.get(f"sensor.edenred_ticket_restaurant_{key}")

    balance = state("balance")
    assert balance.state == "40.0"
    assert balance.attributes["effective"] == 40.0
    assert balance.attributes["pending"] == 0.0
    assert state("vouchers").state == "5"
    last = state("last_redemption")
    assert last.state == "2026-11-07T14:21:50+00:00"
    assert last.attributes["shop"] == "FAKE SHOP"
    assert last.attributes["amount"] == 19.0
    assert last.attributes["vouchers"] == 3
    issuance = state("last_issuance")
    assert issuance.state == "2026-11-02T23:10:00+00:00"
    assert issuance.attributes["amount"] == 8.0
    assert state("spent_this_month").state == "19.0"
    assert state("issued_this_month").state == "8.0"


async def test_zero_balance(hass, aioclient_mock, freezer):
    """A zero balance with null details gives zero vouchers."""
    freezer.move_to("2026-11-17 12:00:00+01:00")
    entry = mock_entry()
    entry.add_to_hass(hass)
    mock_portal(aioclient_mock)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.edenred_ticket_restaurant_balance").state == "0.0"
    assert hass.states.get("sensor.edenred_ticket_restaurant_vouchers").state == "0"
