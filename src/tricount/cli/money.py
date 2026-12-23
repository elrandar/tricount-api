"""Exact money arithmetic: parsing, splitting, balances and formatting."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from typing import TypeVar

from tricount.cli.errors import CliError
from tricount.client import TransactionStatus, TransactionType, Tricount

ZERO_DECIMAL = {
    "BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG",
    "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF",
}  # fmt: skip
SYMBOLS = {"EUR": "€", "GBP": "£", "JPY": "¥", "USD": "$"}

LARGEST = Decimal(10) ** 12

T = TypeVar("T")


def _decimals(currency: str) -> int:
    return 0 if currency in ZERO_DECIMAL else 2


def parse_amount(text: str, currency: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        amount = Decimal("NaN")
    if not amount.is_finite():
        raise CliError(f'"{text}" is not an amount', "Try: tricount add 42.50 Dinner")
    if amount <= 0:
        raise CliError("The amount must be more than zero")
    if amount >= LARGEST:
        raise CliError("That amount is too large")
    unit = Decimal(1).scaleb(-_decimals(currency))
    if amount % unit:
        raise CliError(f"{currency} amounts have at most {_decimals(currency)} decimals")
    return amount.quantize(unit)


def exact(value: str, currency: str) -> Decimal:
    """An amount from Tricount, rounded to what the currency has."""
    return Decimal(value).quantize(Decimal(1).scaleb(-_decimals(currency)))


def split(amount: Decimal, people: Sequence[tuple[T, int]]) -> list[tuple[T, Decimal]]:
    """Split by weight into shares that add up exactly; the first people pay any extra cent."""
    exponent = amount.as_tuple().exponent
    assert isinstance(exponent, int)
    units, weights = int(amount.scaleb(-exponent)), sum(weight for _, weight in people)
    shares = [units * weight // weights for _, weight in people]
    extra = units - sum(shares)
    return [
        (person, Decimal(share + (i < extra)).scaleb(exponent))
        for i, ((person, _), share) in enumerate(zip(people, shares, strict=True))
    ]


def settle(values: dict[str, Decimal]) -> list[tuple[str, str, Decimal]]:
    """Few payments that clear all debts: (from, to, amount)."""
    owes = sorted(((-v, u) for u, v in values.items() if v < 0), reverse=True)
    owed = sorted(((v, u) for u, v in values.items() if v > 0), reverse=True)
    payments = []
    while owes and owed:
        (debt, payer), (credit, receiver) = owes.pop(0), owed.pop(0)
        paid = min(debt, credit)
        payments.append((payer, receiver, paid))
        if debt > paid:
            owes = sorted([*owes, (debt - paid, payer)], reverse=True)
        if credit > paid:
            owed = sorted([*owed, (credit - paid, receiver)], reverse=True)
    return payments


def balances(tricount: Tricount) -> dict[str, Decimal]:
    """Member UUID -> balance. Positive: is owed money. Negative: owes money."""
    result = {m.uuid: Decimal(0) for m in tricount.members}
    for tx in tricount.transactions:
        if tx.status != TransactionStatus.ACTIVE:
            continue
        # Whoever receives shared income holds money that belongs to the others.
        sign = -1 if tx.transaction_type == TransactionType.INCOME else 1
        owner = tx.membership_uuid_owner
        result[owner] = result.get(owner, Decimal(0)) + sign * abs(Decimal(tx.amount.value))
        for a in tx.allocations:
            share = sign * abs(Decimal(a.amount.value))
            result[a.membership_uuid] = result.get(a.membership_uuid, Decimal(0)) - share
    unit = Decimal(1).scaleb(-_decimals(tricount.currency))
    return {uuid: value.quantize(unit) + 0 for uuid, value in result.items()}


def number(amount: Decimal, currency: str) -> str:
    return f"{abs(amount):,.{_decimals(currency)}f}"


def money(amount: Decimal, currency: str) -> str:
    symbol = SYMBOLS.get(currency)
    text = number(amount, currency)
    return f"{symbol}{text}" if symbol else f"{text} {currency}"
