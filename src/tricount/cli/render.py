"""How things look. Names and titles come from other people, so print them as plain text."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from datetime import datetime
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


def pretty() -> bool:
    """Whether a person is reading, rather than a file or another program."""
    return sys.stdout.isatty()  # Rich also says yes to a pipe when FORCE_COLOR is set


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


def warn(message: str, hint: str) -> None:
    """Something minor failed. Not on stdout, which may be piped."""
    console = stderr()
    console.print(Text(f"! {clean(message)}", style="yellow"))
    console.print(Text(f"  {clean(hint)}", style="dim"))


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
        last = tx.category_custom.split()[-1:]
        return last[0] if last and len(last[0]) == 1 and cell_len(last[0]) == 2 else ""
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


def _entries(tricount: Tricount, entries: Sequence[Transaction]) -> Table:
    names = {m.uuid: clean(m.display_name) for m in tricount.members}
    table = Table.grid(padding=(0, 2))
    table.add_column(style="dim", justify="right", no_wrap=True)
    table.add_column(width=2, no_wrap=True)
    table.add_column(max_width=32, no_wrap=True, overflow="ellipsis")
    table.add_column(justify="right", no_wrap=True)
    table.add_column(style="dim", max_width=30, no_wrap=True, overflow="ellipsis")
    for tx in entries:
        who = names.get(tx.membership_uuid_owner, "?")
        sign = ""
        if tx.transaction_type == TransactionType.INCOME:
            sign = "+"
        elif tx.transaction_type == TransactionType.BALANCE:
            to = [a.membership_uuid for a in tx.allocations if Decimal(a.amount.value)]
            who = f"{who} → {', '.join(names.get(u, '?') for u in to)}"
        table.add_row(
            day(tx.date),
            _emoji(tx),
            Text(clean(tx.description)),
            sign + number(Decimal(tx.amount.value), tricount.currency),
            Text(who),
        )
    return table


def day(date: str) -> str:
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    try:
        text = f"{int(date[8:10])} {months[int(date[5:7]) - 1]}"
        return text if date[:4] == str(datetime.now().year) else f"{text} {date[:4]}"
    except (ValueError, IndexError):
        return date[:10]


def _table(table: Table) -> None:
    stdout().print(Padding(table, (0, 2)))


def log(tricount: Tricount, entries: Sequence[Transaction], found: int) -> None:
    _table(_entries(tricount, entries))
    if len(entries) < found:
        note(f"{len(entries)} of {found} · see them all with: --all")


def tricounts(joined: Sequence[Tricount], current: str | None) -> None:
    table = Table.grid(padding=(0, 2))
    table.add_column(width=1, style=ACCENT)
    table.add_column(max_width=40, no_wrap=True, overflow="ellipsis")
    table.add_column(no_wrap=True)
    table.add_column(style="dim", no_wrap=True)
    table.add_column(style="dim", no_wrap=True)
    for t in joined:
        here = t.public_identifier_token == current
        people = sum(m.status == "ACTIVE" for m in t.members)
        table.add_row(
            "●" if here else "",
            Text(clean(t.title), style="bold" if here else ""),
            t.currency,
            f"{people} member{'' if people == 1 else 's'}",
            "archived" if t.is_archived else "",
        )
    stdout().print(table)


def payments(tricount: Tricount, plan: Sequence[tuple[str, str, Decimal]], me: str | None) -> None:
    names = {m.uuid: clean(m.display_name) for m in tricount.members}
    table = Table.grid(padding=(0, 2))
    table.add_column(max_width=24, no_wrap=True, overflow="ellipsis")
    table.add_column(style="dim")
    table.add_column(max_width=24, no_wrap=True, overflow="ellipsis")
    table.add_column(justify="right", no_wrap=True)
    for payer, receiver, amount in plan:
        table.add_row(
            Text(names.get(payer, "Former member"), style="bold" if payer == me else ""),
            "→",
            Text(names.get(receiver, "Former member"), style="bold" if receiver == me else ""),
            money(amount, tricount.currency),
        )
    _table(table)


def overview(tricount: Tricount, me: str | None, entries: Sequence[Transaction]) -> None:
    console = stdout()
    expenses = [
        abs(Decimal(t.amount.value))  # edited expenses can be stored with the other sign
        for t in tricount.transactions
        if t.status == TransactionStatus.ACTIVE and t.transaction_type == TransactionType.NORMAL
    ]
    total = sum(expenses, Decimal(0))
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
    if entries:
        _table(_entries(tricount, entries[:LATEST]))
    else:
        note("Nothing here yet. Add the first expense: tricount add 42.50 Dinner")
    console.print()
