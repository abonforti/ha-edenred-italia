"""Test helpers: fake portal served through aioclient_mock."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.edenred_it import api
from custom_components.edenred_it.const import (
    CONF_REFRESH_TOKEN,
    DOMAIN,
    JSONWS_URL,
    PORTAL_URL,
    SSO_TOKEN_URL,
)

FIXTURES = Path(__file__).parent / "fixtures"
HTML = "<script>Liferay.authToken = 'fake-p-auth';</script>"


def load(name: str) -> Any:
    """Load a JSON fixture."""
    return json.loads((FIXTURES / f"{name}.json").read_text())


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations."""


@pytest.fixture(autouse=True)
def no_retry_sleep(monkeypatch):
    """Do not wait between session object retries."""
    monkeypatch.setattr(api, "SESSION_RETRY_DELAYS", (0, 0, 0))


def mock_entry(token: str = "old-token") -> MockConfigEntry:
    """Return a config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="12345",
        title="Edenred Ticket Restaurant",
        data={CONF_REFRESH_TOKEN: token},
    )


def mock_portal(
    mocker: AiohttpClientMocker,
    *,
    sessions: list[str] | None = None,
    balances: dict[str, str] | None = None,
    movements: str = "movements",
    token_status: int = 200,
    portal_ok: bool = True,
) -> dict[str, Any]:
    """Register the fake SSO and portal. Returns a dict with call counters."""
    state: dict[str, Any] = {"session_calls": 0, "sso_calls": 0}
    sessions = sessions or ["session_cloud"]
    balances = balances or {"CARD-CLOUD": "balance_zero"}

    if token_status == 200:
        mocker.post(
            SSO_TOKEN_URL,
            json={
                "access_token": "fake-access",
                "refresh_token": "new-token",
                "expires_in": 3600,
                "token_type": "Bearer",
            },
        )
    else:
        mocker.post(SSO_TOKEN_URL, status=token_status, json={"error": "invalid_grant"})

    async def sso(method, url, data):
        state["sso_calls"] += 1
        if not portal_ok:
            return AiohttpClientMockResponse(
                method, URL(f"{PORTAL_URL}/c/portal/login"), text="login"
            )
        return AiohttpClientMockResponse(
            method, URL(f"{PORTAL_URL}/group/portale-beneficiari"), text=HTML
        )

    mocker.get(f"{PORTAL_URL}/nup/sso", side_effect=sso)

    async def invoke(method, url, data):
        assert data["p_auth"] == "fake-p-auth"
        ((name, args),) = json.loads(data["cmd"]).items()
        name = name.rsplit("/", 1)[1]
        if name == "get-session-object":
            idx = min(state["session_calls"], len(sessions) - 1)
            state["session_calls"] += 1
            return AiohttpClientMockResponse(method, url, json=load(sessions[idx]))
        param = json.loads(args["parameter"])
        if args["operationKey"] == "pb.getSaldoCarte":
            card = param["carteValues"].split(";")[1].rstrip("|")
            return AiohttpClientMockResponse(method, url, json=load(balances[card]))
        return AiohttpClientMockResponse(method, url, json=load(movements))

    mocker.post(JSONWS_URL, side_effect=invoke)
    return state
