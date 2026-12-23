"""Machine-readable output: tab-separated text, JSON and CSV."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable
from dataclasses import asdict
from decimal import Decimal
from typing import Any

from tricount.cli.money import exact
from tricount.cli.render import clean
from tricount.client import Transaction, TransactionStatus, Tricount

KINDS = {"NORMAL": "expense", "INCOME": "income", "BALANCE": "repayment"}


def plain(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


def print_json(data: Any) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False)
    # Escape what could control the terminal; json leaves some of it as it is.
    print("".join(c if c.isprintable() or c in "\n\u200d" else json.dumps(c)[1:-1] for c in text))


def print_rows(rows: Iterable[Iterable[Any]]) -> None:
    for row in rows:
        print("\t".join(clean(str(value)) for value in row))


def active(tricount: Tricount) -> list[Transaction]:
    """Entries that count, newest first."""
    entries = [t for t in tricount.transactions if t.status == TransactionStatus.ACTIVE]
    return sorted(entries, key=lambda t: (t.date, t.id or 0), reverse=True)


def entry(tricount: Tricount, tx: Transaction) -> dict[str, Any]:
    names = {m.uuid: m.display_name for m in tricount.members}
    return {
        "id": tx.id,
        "date": tx.date[:19],
        "type": KINDS[tx.transaction_type.value],
        "description": tx.description,
        "amount": plain(abs(exact(tx.amount.value, tricount.currency))),
        "currency": tricount.currency,
        "by": names.get(tx.membership_uuid_owner, ""),
        "category": tx.category_custom or (tx.category or "").replace("UNCATEGORIZED", ""),
        "shares": [
            {
                "member": a.membership_uuid,
                "name": names.get(a.membership_uuid, ""),
                "amount": plain(abs(exact(a.amount.value, tricount.currency))),
            }
            for a in tx.allocations
        ],
    }


def _cell(text: str) -> str:
    """Stop spreadsheets from running other people's text as a formula."""
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def to_csv(tricount: Tricount, printed: bool = False) -> str:
    """The entries as CSV. When printed, without what could control the terminal."""

    def cell(text: str) -> str:
        return _cell(clean(text) if printed else text)

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    fields = ["date", "type", "description", "amount", "currency", "by", "category"]
    writer.writerow(fields + [cell(m.display_name) for m in tricount.members])
    for tx in reversed(active(tricount)):
        row = entry(tricount, tx)
        shares = {
            a.membership_uuid: plain(abs(exact(a.amount.value, tricount.currency)))
            for a in tx.allocations
        }
        writer.writerow(
            [cell(row[f]) if isinstance(row[f], str) else row[f] for f in fields]
            + [shares.get(m.uuid, 0) for m in tricount.members]
        )
    return out.getvalue()


def to_json(tricount: Tricount) -> str:
    return json.dumps(asdict(tricount), indent=2, ensure_ascii=False) + "\n"
