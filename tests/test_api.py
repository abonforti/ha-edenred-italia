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
