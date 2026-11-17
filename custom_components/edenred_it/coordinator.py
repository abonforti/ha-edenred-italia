"""Data update coordinator for Edenred Italia."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    CardBalance,
    EdenredAuthError,
    EdenredClient,
    EdenredError,
    Movement,
    new_session,
)
from .const import CONF_REFRESH_TOKEN, DOMAIN, MOVEMENTS_LOOKBACK_DAYS, UPDATE_INTERVAL

if TYPE_CHECKING:
    from . import EdenredConfigEntry

_LOGGER = logging.getLogger(__name__)


@dataclass
class EdenredData:
    """Data exposed to the sensors."""

    balance_total: Decimal
    balance_effective: Decimal
    balance_pending: Decimal
    vouchers_count: int
    voucher_value: Decimal | None
    last_redemption: Movement | None
    last_issuance: Movement | None
    spent_this_month: Decimal
    issued_this_month: Decimal
    cards_count: int
    card_types: list[str]


def build_data(
    card_types: list[str],
    balances: list[CardBalance],
    movements: list[Movement],
    month_start: datetime,
) -> EdenredData:
    """Combine balances (summed over all cards) and movements."""
    voucher_value = next((b.voucher_value for b in balances if b.voucher_value), None)
    if voucher_value is None and movements:
        voucher_value = movements[0].voucher_value
    issuances = [m for m in movements if m.is_issuance]
    redemptions = [m for m in movements if m.is_redemption]
    return EdenredData(
        balance_total=sum((b.total for b in balances), Decimal(0)),
        balance_effective=sum((b.effective for b in balances), Decimal(0)),
        balance_pending=sum((b.pending for b in balances), Decimal(0)),
        vouchers_count=sum(b.vouchers for b in balances),
        voucher_value=voucher_value,
        last_redemption=max(redemptions, key=lambda m: m.when, default=None),
        last_issuance=max(issuances, key=lambda m: m.when, default=None),
        spent_this_month=sum((m.amount for m in redemptions if m.when >= month_start), Decimal(0)),
        issued_this_month=sum((m.amount for m in issuances if m.when >= month_start), Decimal(0)),
        cards_count=len(card_types),
        card_types=card_types,
    )


class EdenredCoordinator(DataUpdateCoordinator[EdenredData]):
    """Fetch balance and movements from the Edenred portal."""

    config_entry: EdenredConfigEntry

    def __init__(self, hass: HomeAssistant, entry: EdenredConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self._lock = asyncio.Lock()

    async def _async_update_data(self) -> EdenredData:
        async with self._lock:
            session = new_session(self.hass)
            try:
                client = EdenredClient(session, self.config_entry.data[CONF_REFRESH_TOKEN])
                try:
                    new_token = await client.refresh()
                    # The refresh token rotates: persist it before anything else
                    # can fail, otherwise the stored one would be dead.
                    self.hass.config_entries.async_update_entry(
                        self.config_entry,
                        data={**self.config_entry.data, CONF_REFRESH_TOKEN: new_token},
                    )
                    await client.open_portal()
                    account = await client.session_object()
                    balances = await client.balance(account)
                    now = dt_util.now()
                    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                    since = min(
                        month_start.date(),
                        now.date() - timedelta(days=MOVEMENTS_LOOKBACK_DAYS),
                    )
                    movements = await client.movements(account, since, now.date())
                except EdenredAuthError as err:
                    raise ConfigEntryAuthFailed("Refresh token no longer valid") from err
                except EdenredError as err:
                    raise UpdateFailed(str(err)) from err
            finally:
                session.detach()
        return build_data(
            [c.type_desc for c in account.cards],
            balances,
            movements,
            month_start,
        )
