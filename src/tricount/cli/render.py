"""How things look. Names and titles come from other people, so print them as plain text."""

from __future__ import annotations

from decimal import Decimal

from rich.cells import cell_len
from rich.console import Console
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from tricount.cli.money import balances, money, number
from tricount.client import Transaction, TransactionStatus, TransactionType, Tricount

ACCENT = "cyan"
OWED = "green"
OWES = "yellow"
BAR = 15
LATEST = 5
WIDTH = 72

# All exactly two cells wide, unlike some of the app's own, so columns stay aligned.
EMOJI = {
    "TRAVEL": "🏨",
    "ENTERTAINMENT": "🎤",
    "GROCERIES": "🛒",
    "HEALTHCARE": "🦷",
    "INSURANCE": "🧯",
    "RENT_AND_UTILITIES": "🏠",
    "FOOD_AND_DRINK": "🍔",
    "SHOPPING": "👜",
    "TRANSPORT": "🚕",
}


def stdout() -> Console:
    return Console(highlight=False)


def stderr() -> Console:
    return Console(stderr=True, highlight=False)


def clean(text: str) -> str:
    """Drop control characters, which could otherwise rewrite the terminal."""
    return "".join(c if c.isprintable() or c in "\u200d" else " " for c in text).strip()


def done(message: str) -> None:
    stdout().print(Text.assemble(("✓ ", OWED), message))


def note(message: str) -> None:
    stdout().print(Text(f"  {message}", style="dim"))


def error(message: str, hint: str | None = None) -> None:
    console = stderr()
    console.print(Text.assemble(("✗ ", "bold red"), clean(message)))
    if hint:
        console.print(Text(f"  {clean(hint)}", style="dim"))


def position(value: Decimal, currency: str) -> str:
    if not value:
        return "You are all settled up"
    return f"You {'are owed' if value > 0 else 'owe'} {money(value, currency)}"


def _emoji(tx: Transaction) -> str:
    if tx.category_custom:
        last = tx.category_custom.split()[-1]
        return last if len(last) == 1 and cell_len(last) == 2 else ""
    return EMOJI.get(tx.category or "", "")


def _balances(tricount: Tricount, me: str | None) -> Table:
    values = balances(tricount)
    names = {m.uuid: clean(m.display_name) for m in tricount.members if m.status == "ACTIVE"}
    rows = sorted(
        ((names.get(u, "Former member"), v, u) for u, v in values.items() if u in names or v),
        key=lambda row: (-row[1], row[0].casefold()),
    )
    largest = max((abs(v) for _, v, _ in rows), default=Decimal(0))
    table = Table.grid(padding=(0, 2))
    table.add_column(max_width=24, no_wrap=True, overflow="ellipsis")
    table.add_column(justify="right", no_wrap=True)
    table.add_column(no_wrap=True)
    table.add_column(style="dim", no_wrap=True)
    for name, value, uuid in rows:
        style = OWED if value > 0 else OWES if value < 0 else "dim"
        sign = "+" if value > 0 else "−" if value < 0 else ""
        bar = "█" * max(1, round(BAR * abs(value) / largest)) if value else ""
        table.add_row(
            Text(name, style="bold" if uuid == me else ""),
            Text(sign + number(value, tricount.currency), style=style),
            Text(bar, style=style),
            "you" if uuid == me else "",
        )
    return table


def _latest(tricount: Tricount) -> Table:
    names = {m.uuid: clean(m.display_name) for m in tricount.members}
    active = [t for t in tricount.transactions if t.status == TransactionStatus.ACTIVE]
    table = Table.grid(padding=(0, 2))
    table.add_column(style="dim", justify="right", no_wrap=True)
    table.add_column(width=2, no_wrap=True)
    table.add_column(max_width=32, no_wrap=True, overflow="ellipsis")
    table.add_column(justify="right", no_wrap=True)
    table.add_column(style="dim", max_width=30, no_wrap=True, overflow="ellipsis")
    for tx in sorted(active, key=lambda t: (t.date, t.id or 0), reverse=True)[:LATEST]:
        who = names.get(tx.membership_uuid_owner, "?")
        sign = ""
        if tx.transaction_type == TransactionType.INCOME:
            sign = "+"
        elif tx.transaction_type == TransactionType.BALANCE:
            to = [a.membership_uuid for a in tx.allocations if Decimal(a.amount.value)]
            who = f"{who} → {', '.join(names.get(u, '?') for u in to)}"
        table.add_row(
            _day(tx.date),
            _emoji(tx),
            Text(clean(tx.description)),
            sign + number(Decimal(tx.amount.value), tricount.currency),
            Text(who),
        )
    return table


def _day(date: str) -> str:
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    try:
        return f"{int(date[8:10])} {months[int(date[5:7]) - 1]}"
    except (ValueError, IndexError):
        return date[:10]


def overview(tricount: Tricount, me: str | None) -> None:
    console = stdout()
    expenses = [
        Decimal(t.amount.value)
        for t in tricount.transactions
        if t.status == TransactionStatus.ACTIVE and t.transaction_type == TransactionType.NORMAL
    ]
    total = abs(sum(expenses, Decimal(0)))
    count = f"{len(expenses)} expense{'' if len(expenses) == 1 else 's'}"
    header = Table.grid(expand=True)
    header.add_column(no_wrap=True, overflow="ellipsis", ratio=1)
    header.add_column(style="dim", justify="right", no_wrap=True)
    header.add_row(
        Text(clean(tricount.title), style=f"bold {ACCENT}"),
        f"{count} · {money(total, tricount.currency)}",
    )
    console.print()
    console.print(header, width=min(WIDTH, console.width))
    console.print()
    console.print(Padding(_balances(tricount, me), (0, 2)))
    console.print()
    if any(t.status == TransactionStatus.ACTIVE for t in tricount.transactions):
        console.print(Padding(_latest(tricount), (0, 2)))
    else:
        note("Nothing here yet. Add the first expense: tricount add 42.50 Dinner")
    console.print()
