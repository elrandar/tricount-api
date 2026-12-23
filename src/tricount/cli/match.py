"""Turning what people type into members, tricounts, categories and dates."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from difflib import get_close_matches
from typing import TypeVar

from tricount.cli.errors import CliError
from tricount.client import Category

T = TypeVar("T")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def token_from(link: str) -> str:
    """Accept a sharing link or a bare token."""
    token = link.split("?")[0].split("#")[0].rstrip("/").rsplit("/", 1)[-1]
    if not (token.startswith("t") and token.isalnum()):
        raise CliError(
            f'"{link}" is not a sharing link', "It looks like https://tricount.com/tABC123xyz"
        )
    return token


def find(
    query: str,
    options: Sequence[tuple[str, T]],
    what: str,
    where: str = "",
    codes: Sequence[str] = (),
) -> T:
    """
    Match an exact name, then a unique start, then a unique part of a name.

    Codes, one per option, tell apart options that have the same name.
    """
    if query.strip() in codes:
        return options[codes.index(query.strip())][1]
    wanted = query.strip().casefold()
    names = [name.casefold() for name, _ in options]
    for matches in (
        [i for i, n in enumerate(names) if n == wanted],
        [i for i, n in enumerate(names) if wanted and n.startswith(wanted)],
        [i for i, n in enumerate(names) if wanted and wanted in n],
    ):
        if len(matches) == 1:
            return options[matches[0]][1]
        if matches:
            listed = [options[i][0] for i in matches]
            hint = None
            if codes and len({n.casefold() for n in listed}) < len(listed):
                listed = [f"{options[i][0]} ({codes[i]})" for i in matches]
                hint = "Use the code in brackets instead of the name."
            raise CliError(f'"{query}" matches several: {", ".join(listed)}', hint)
    close = get_close_matches(wanted, names, n=1, cutoff=0.5)
    if close:
        hint = f"Did you mean {options[names.index(close[0])][0]}?"
    else:
        hint = "Choose from: " + ", ".join(name for name, _ in options)
    raise CliError(f'No {what} called "{query}"{where}', hint)


def find_category(query: str) -> Category:
    options = [(c.value.lower().replace("_and_", "-").replace("_", "-"), c) for c in Category]
    return find(query, options, "category")


def parse_day(text: str | None, now: datetime) -> datetime:
    day = "today" if text is None else text.strip().lower()
    if day == "today":
        return now
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    if day == "yesterday":
        return noon - timedelta(days=1)
    if day in WEEKDAYS:  # the most recent one before today
        return noon - timedelta(days=(now.weekday() - WEEKDAYS.index(day) - 1) % 7 + 1)
    try:
        return datetime.strptime(day, "%Y-%m-%d").replace(hour=12)
    except ValueError:
        raise CliError(
            f'"{text}" is not a day', "Use yesterday, a weekday, or a date like 2026-12-18"
        ) from None
