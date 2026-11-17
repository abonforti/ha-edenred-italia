"""Client for the Edenred Italia beneficiary portal.

Only HTTP status codes and method names are ever logged: tokens and personal
data must never reach the logs.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .const import (
    ACCEPT_LANGUAGE,
    CLIENT_ID,
    ISSUANCE_CODES,
    JSONWS_PREFIX,
    JSONWS_URL,
    MOVEMENT_TYPES,
    PORTAL_PAGE,
    PORTAL_URL,
    REDEMPTION_CODES,
    REDEMPTION_PREFIX,
    REQUEST_TIMEOUT,
    SSO_TOKEN_URL,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)

ROME = ZoneInfo("Europe/Rome")

# Seconds to wait between attempts when the session object is still empty
# right after the SSO handoff (4 attempts in total).
SESSION_RETRY_DELAYS: tuple[float, ...] = (2, 4, 6)

_AUTH_TOKEN_RE = re.compile(r"""Liferay\.authToken\s*=\s*['"]([^'"]+)""")


class EdenredError(Exception):
    """Generic error talking to Edenred."""


class EdenredAuthError(EdenredError):
    """The refresh token is not valid (anymore)."""


def parse_decimal(value: Any) -> Decimal:
    """Parse "0", "8", "8,00", "1.234,56" (or a number) into a Decimal."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool) or value is None:
        raise EdenredError("Invalid number")
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip()
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation as err:
        raise EdenredError("Invalid number") from err


@dataclass(frozen=True)
class Card:
    """A support (physical card, cloud, smartphone) holding vouchers."""

    card_id: str = field(repr=False)
    expiry: str
    type_code: str
    type_desc: str


@dataclass(frozen=True)
class Account:
    """The beneficiary and the supports of the SMART product."""

    beneficiary_id: str = field(repr=False)
    username: str = field(repr=False)
    employee_code: str = field(repr=False)
    circuit: str
    cards: list[Card]


@dataclass(frozen=True)
class CardBalance:
    """Balance of a single card."""

    total: Decimal
    effective: Decimal
    pending: Decimal
    vouchers: int
    voucher_value: Decimal | None


@dataclass(frozen=True)
class Movement:
    """A grouped movement (issuance or redemption)."""

    when: datetime
    code: str
    amount: Decimal
    vouchers: int
    shop: str | None
    voucher_value: Decimal | None

    @property
    def is_issuance(self) -> bool:
        """Return True for an issuance."""
        return self.code in ISSUANCE_CODES

    @property
    def is_redemption(self) -> bool:
        """Return True for a redemption."""
        return self.code in REDEMPTION_CODES


def new_session(hass: HomeAssistant) -> aiohttp.ClientSession:
    """Create a session with its own cookie jar; call detach() when done."""
    return async_create_clientsession(
        hass,
        auto_cleanup=False,
        cookie_jar=aiohttp.CookieJar(),
        timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
    )


def parse_movements(rows: list[dict[str, Any]]) -> list[Movement]:
    """Group the per-voucher rows into movements, newest first."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        code = str(row.get("codOperazione", ""))
        if code not in ISSUANCE_CODES and code not in REDEMPTION_CODES:
            continue
        details = row.get("elencoDettagli") or [{}]
        key = (str(row.get("dataOperazione", "")), code, str(details[0].get("eserCd", "")))
        groups[key].append(row)

    movements: list[Movement] = []
    for (when_text, code, _), group in groups.items():
        try:
            when = datetime.strptime(when_text, "%d/%m/%Y %H:%M:%S").replace(tzinfo=ROME)
            amount = Decimal(0)
            vouchers = 0
            for row in group:
                count = int(parse_decimal(row.get("numBuoni") or 1))
                amount += parse_decimal(row["valBuono"]) * count
                vouchers += count
            value = parse_decimal(group[0]["valBuono"])
        except (ValueError, KeyError) as err:
            raise EdenredError("Unexpected movement format") from err
        first = group[0]
        details = first.get("elencoDettagli") or [{}]
        shop = None
        if code in REDEMPTION_CODES:
            desc = str(first.get("descOperazione") or "")
            if desc.startswith(REDEMPTION_PREFIX):
                shop = desc.removeprefix(REDEMPTION_PREFIX).strip() or None
            shop = shop or details[0].get("insegna")
        movements.append(Movement(when, code, amount, vouchers, shop, value))
    movements.sort(key=lambda m: m.when, reverse=True)
    return movements


class EdenredClient:
    """Talks to the SSO endpoint and to the Liferay JSON web services."""

    def __init__(self, session: aiohttp.ClientSession, refresh_token: str) -> None:
        """Initialize the client."""
        self._session = session
        self._refresh_token = refresh_token
        self._access_token = ""
        self._p_auth: str | None = None

    @property
    def _headers(self) -> dict[str, str]:
        return {"User-Agent": USER_AGENT, "Accept-Language": ACCEPT_LANGUAGE}

    async def refresh(self) -> str:
        """Exchange the refresh token; return the new (rotated) refresh token."""
        try:
            async with self._session.post(
                SSO_TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": self._refresh_token,
                    "client_id": CLIENT_ID,
                },
                headers=self._headers,
            ) as resp:
                status = resp.status
                if status == 400:
                    _LOGGER.debug("Token refresh rejected (HTTP 400)")
                    raise EdenredAuthError("Refresh token rejected")
                if status != 200:
                    raise EdenredError(f"Token refresh failed (HTTP {status})")
                payload = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise EdenredError("Token refresh failed") from err
        try:
            self._access_token = payload["access_token"]
            self._refresh_token = payload["refresh_token"]
        except (KeyError, TypeError) as err:
            raise EdenredError("Unexpected token response") from err
        return self._refresh_token

    async def open_portal(self) -> None:
        """Hand the access token over to the portal and read its CSRF token."""
        try:
            async with self._session.get(
                f"{PORTAL_URL}/nup/sso",
                params={
                    "redirectPage": f"{PORTAL_PAGE}?language=it-IT",
                    "accessToken": self._access_token,
                },
                headers=self._headers,
                allow_redirects=True,
            ) as resp:
                status = resp.status
                final_path = resp.url.path
                html = await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise EdenredError("Portal handoff failed") from err
        if status != 200:
            raise EdenredError(f"Portal handoff failed (HTTP {status})")
        match = _AUTH_TOKEN_RE.search(html)
        if PORTAL_PAGE not in final_path or not match:
            raise EdenredError("Portal changed or blocked")
        self._p_auth = match.group(1)

    async def _invoke(self, method: str, args: dict[str, Any]) -> Any:
        if self._p_auth is None:
            raise EdenredError("Portal session not open")
        cmd = {f"{JSONWS_PREFIX}{method}": args}
        try:
            async with self._session.post(
                JSONWS_URL,
                data={"cmd": json.dumps(cmd), "p_auth": self._p_auth},
                headers={**self._headers, "X-Requested-With": "XMLHttpRequest"},
            ) as resp:
                status = resp.status
                if status != 200:
                    raise EdenredError(f"{method} failed (HTTP {status})")
                payload = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise EdenredError(f"{method} failed") from err
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except ValueError as err:
                raise EdenredError(f"{method} returned an unexpected body") from err
        if isinstance(payload, dict) and "exception" in payload:
            raise EdenredError(f"{method} returned an error")
        return payload

    async def _web_service(self, operation: str, parameter: dict[str, Any]) -> Any:
        return await self._invoke(
            "call-web-service",
            {"operationKey": operation, "parameter": json.dumps(parameter)},
        )

    async def session_object(self) -> Account:
        """Return the SMART account, retrying while the portal warms up."""
        attempts = len(SESSION_RETRY_DELAYS) + 1
        for attempt in range(attempts):
            payload = await self._invoke(
                "get-session-object",
                {"parameter": json.dumps({"username": "usr28082020"})},
            )
            account = _parse_account(payload)
            if account is not None:
                return account
            if attempt < attempts - 1:
                await asyncio.sleep(SESSION_RETRY_DELAYS[attempt])
        raise EdenredError("No SMART product found")

    async def balance(self, account: Account) -> list[CardBalance]:
        """Return the balance of each card."""
        result = []
        for card in account.cards:
            payload = await self._web_service(
                "pb.getSaldoCarte",
                {
                    "username": account.username,
                    "tipo": "1",
                    "circuito": account.circuit,
                    "carteValues": f"{card.expiry};{card.card_id}|",
                    "codTipoGruppoBadge": card.type_code,
                    "datiSaldo": True,
                    "datiSaldiScadenzaValBuono": True,
                    "datiDettagliOperazioni": False,
                },
            )
            result.append(_parse_balance(payload))
        return result

    async def movements(self, account: Account, since: date, until: date) -> list[Movement]:
        """Return grouped issuances and redemptions between two dates."""
        params = ";".join(
            [
                "flTitolari:1",
                f"circCd:{account.circuit}",
                f"dataDa:{since:%d/%m/%Y}",
                f"dataA:{until:%d/%m/%Y}",
                "listaCarte:" + ",".join(card.card_id for card in account.cards),
                f"tipoOper:{MOVEMENT_TYPES}",
                f"matricola:{account.employee_code}",
            ]
        )
        payload = await self._web_service(
            "pb.getLogOperazioni", {"username": account.username, "params": params}
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("return"), list):
            raise EdenredError("Unexpected movements response")
        return parse_movements(payload["return"])


def _parse_account(payload: Any) -> Account | None:
    """Extract the SMART product; None if it is not there (yet)."""
    if not isinstance(payload, dict):
        return None
    for product in payload.get("prodotti") or []:
        if product.get("type") != "SMART":
            continue
        data = product.get("sessionDataBenaProd") or {}
        person = data.get("beneficiario") or {}
        cards = [
            Card(
                card_id=str(c["cardCdSid"]),
                expiry=str(c["dataFineValidita"]),
                type_code=str(c["tipoCarta"]),
                type_desc=str(c.get("descTipoCarta", "")),
            )
            for c in data.get("smartCards") or []
            if "cardCdSid" in c
        ]
        try:
            return Account(
                beneficiary_id=str(person["idBeneficiario"]),
                username=str(person["authUsername"]),
                employee_code=str(person["dipeCd"]),
                circuit=str(product["circuito"]["codice"]),
                cards=cards,
            )
        except (KeyError, TypeError):
            return None
    return None


def _parse_balance(payload: Any) -> CardBalance:
    if not isinstance(payload, dict) or "saldoTotale" not in payload:
        raise EdenredError("Unexpected balance response")
    details = payload.get("dettagliSaldoTotale") or []
    vouchers = 0
    value: Decimal | None = None
    for item in details:
        vouchers += int(parse_decimal(item.get("quantita", 0)))
        if value is None and item.get("valore") is not None:
            value = parse_decimal(item["valore"])
    return CardBalance(
        total=parse_decimal(payload["saldoTotale"]),
        effective=parse_decimal(payload.get("saldoEffettivo", 0)),
        pending=parse_decimal(payload.get("saldoInAttesa", 0)),
        vouchers=vouchers,
        voucher_value=value,
    )
