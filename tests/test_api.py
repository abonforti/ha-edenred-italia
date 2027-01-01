"""Tests for the pure parsing helpers."""

from decimal import Decimal

import pytest

from custom_components.edenred_it.api import EdenredError, parse_decimal, parse_movements

from .conftest import load


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", Decimal(0)),
        ("8", Decimal(8)),
        ("8,00", Decimal("8.00")),
        ("1.234,56", Decimal("1234.56")),
        (8, Decimal(8)),
        (8.5, Decimal("8.5")),
    ],
)
def test_parse_decimal(raw, expected):
    """Numbers in the portal formats are parsed."""
    assert parse_decimal(raw) == expected


@pytest.mark.parametrize("raw", ["abc", None, ""])
def test_parse_decimal_invalid(raw):
    """Garbage raises EdenredError."""
    with pytest.raises(EdenredError):
        parse_decimal(raw)


def test_parse_movements_grouping():
    """Rows of one redemption are merged, transfers are ignored."""
    moves = parse_movements(load("movements")["return"])
    assert [m.code for m in moves] == ["04", "01", "03"]
    redemption, small_issuance, big_issuance = moves
    assert redemption.amount == Decimal(19)
    assert redemption.vouchers == 3
    assert redemption.shop == "FAKE SHOP"
    assert redemption.when.isoformat() == "2026-11-07T15:21:50+01:00"
    assert big_issuance.amount == Decimal(176)
    assert big_issuance.vouchers == 22
    assert big_issuance.shop is None
    assert small_issuance.amount == Decimal(8)


async def test_open_portal_keeps_session_across_http_redirect(hass, aioclient_mock):
    """The portal redirects through plain http with a malformed Set-Cookie header.

    The session cookie must survive and the client must go back to https.
    """
    from yarl import URL

    from custom_components.edenred_it.api import EdenredClient, new_session
    from custom_components.edenred_it.const import PORTAL_URL

    from .conftest import HTML

    aioclient_mock.get(
        f"{PORTAL_URL}/nup/sso",
        status=302,
        headers={
            "Location": "http://beneficiari.edenred.it/group/portale-beneficiari?language=it-IT",
            "Set-Cookie": "JSESSIONID=abc; Path=/; HttpOnly;HttpOnly;Secure",
        },
    )
    aioclient_mock.get(f"{PORTAL_URL}/group/portale-beneficiari", text=HTML)

    session = new_session(hass)
    try:
        client = EdenredClient(session, "token")
        client._access_token = "access"
        await client.open_portal()
    finally:
        session.detach()

    _method, url, _, headers = aioclient_mock.mock_calls[-1]
    assert URL(str(url)).scheme == "https"
    assert URL(str(url)).path == "/group/portale-beneficiari"
    assert "JSESSIONID=abc" in headers["Cookie"]
    assert client._p_auth == "fake-p-auth"


async def test_open_portal_follows_json_redirect_page(hass, aioclient_mock):
    """Since 2026-11 the handoff answers 200 with a JSON redirectPage instead of a 302."""
    from yarl import URL

    from custom_components.edenred_it.api import EdenredClient, new_session
    from custom_components.edenred_it.const import PORTAL_URL

    from .conftest import HTML

    aioclient_mock.get(
        f"{PORTAL_URL}/nup/sso",
        json={"redirectPage": "/group/portale-beneficiari?language=it-IT"},
        headers={
            "Content-Type": "application/json;charset=UTF-8",
            "Set-Cookie": "JSESSIONID=abc; Path=/; HttpOnly;HttpOnly;Secure",
        },
    )
    aioclient_mock.get(f"{PORTAL_URL}/group/portale-beneficiari", text=HTML)

    session = new_session(hass)
    try:
        client = EdenredClient(session, "token")
        client._access_token = "access"
        await client.open_portal()
    finally:
        session.detach()

    _method, url, _, headers = aioclient_mock.mock_calls[-1]
    assert URL(str(url)).path == "/group/portale-beneficiari"
    assert URL(str(url)).query["language"] == "it-IT"
    assert "JSESSIONID=abc" in headers["Cookie"]
    assert client._p_auth == "fake-p-auth"


@pytest.mark.parametrize(
    ("target", "message"),
    [
        ("https://maintenance-page.edenred.com", "under maintenance"),
        ("https://example.com", "redirected to example.com"),
    ],
)
async def test_open_portal_does_not_leave_the_portal(hass, aioclient_mock, target, message):
    """A redirect to another site is not followed: it carries the access token."""
    from yarl import URL

    from custom_components.edenred_it.api import EdenredClient, new_session
    from custom_components.edenred_it.const import PORTAL_URL

    aioclient_mock.get(
        f"{PORTAL_URL}/nup/sso", status=307, headers={"Location": f"{target}/nup/sso?accessToken=x"}
    )
    aioclient_mock.get(f"{target}/nup/sso", text="")

    session = new_session(hass)
    try:
        client = EdenredClient(session, "token")
        client._access_token = "access"
        with pytest.raises(EdenredError, match=message) as err:
            await client.open_portal()
    finally:
        session.detach()
    assert "accessToken" not in str(err.value)
    assert [call[1].host for call in aioclient_mock.mock_calls] == [URL(PORTAL_URL).host]
