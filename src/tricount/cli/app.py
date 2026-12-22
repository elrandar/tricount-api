"""The commands."""

from __future__ import annotations

import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Optional, TypeVar

import requests
import typer

from tricount import __version__
from tricount.cli import render
from tricount.cli.errors import CliError
from tricount.cli.match import find, find_category, parse_day, token_from
from tricount.cli.money import balances, money, parse_amount, split_evenly
from tricount.cli.state import State, connect
from tricount.client import CredentialsNotReusableError, Member, Tricount, TricountAPI

T = TypeVar("T")

app = typer.Typer(
    help="Split expenses from your terminal. Run it alone to see the current tricount.",
    epilog="Unofficial: not affiliated with Tricount or bunq.",
    pretty_exceptions_enable=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)


@contextmanager
def _working(text: str) -> Iterator[None]:
    with render.stderr().status(text, spinner="dots", spinner_style=render.ACCENT):
        yield


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _choose(question: str, options: Sequence[tuple[str, T]], otherwise: str) -> T:
    if not _interactive():
        raise CliError(question, otherwise)
    import questionary

    style = questionary.Style(
        [
            ("qmark", "fg:ansicyan"),
            ("question", "bold"),
            ("pointer", "fg:ansicyan bold"),
            ("highlighted", "fg:ansicyan"),
            ("answer", "fg:ansicyan"),
            ("instruction", "fg:ansibrightblack"),
        ]
    )
    choices = [questionary.Choice(name, value=i) for i, (name, _) in enumerate(options)]
    index: int = questionary.select(
        question, choices=choices, pointer="❯", instruction=" ", style=style
    ).unsafe_ask()
    return options[index][1]


def _members(tricount: Tricount) -> list[tuple[str, Member]]:
    return [(render.clean(m.display_name), m) for m in tricount.members if m.status == "ACTIVE"]


def _person(tricount: Tricount, name: str, me: Member | None = None) -> Member:
    if me and name.strip().lower() == "me":
        return me
    where = f" in {render.clean(tricount.title)}"
    return find(name, _members(tricount), "member", where)


def _pick_tricount(api: TricountAPI, name: str) -> str:
    options = [(render.clean(t.title), t) for t in api.list_tricounts()]
    if not options:
        raise CliError("You haven't joined any tricount yet", "Start with: tricount join LINK")
    return find(name, options, "tricount").public_identifier_token


def _identify(state: State, tricount: Tricount, name: str | None) -> Member:
    """
    Find out who the user is, and remember it on this computer only.

    Tricount links every new account to the first member, so its answer can't be
    trusted. Correcting it there resets the first member's name for everybody.
    """
    token = tricount.public_identifier_token
    known = tricount.get_member_by_uuid(state.me.get(token, ""))
    if known and known.status == "ACTIVE" and not name:
        return known
    if name:
        me = _person(tricount, name)
    else:
        me = _choose(
            "Which one are you?",
            _members(tricount),
            f"Tell me with: tricount join {token} --as NAME",
        )
    state.me[token] = me.uuid
    state.save()
    return me


def _current(state: State) -> str:
    if not state.current:
        raise CliError("No tricount selected yet", "Start with: tricount join LINK")
    return state.current


def _version(show: bool) -> None:
    if show:
        typer.echo(f"tricount {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def overview(
    ctx: typer.Context,
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show the version.")
    ] = False,
) -> None:
    if ctx.invoked_subcommand:
        return
    state = State.load()
    token = _current(state)
    with _working("Loading"):
        tricount = connect().get_tricount(token)
    render.overview(tricount, state.me.get(token))


@app.command()
def join(
    link: Annotated[
        str, typer.Argument(metavar="LINK", help="Sharing link, or just its last part.")
    ],
    name: Annotated[
        Optional[str], typer.Option("--as", metavar="NAME", help="Which member you are.")
    ] = None,
) -> None:
    """Join a tricount and make it the current one."""
    token = token_from(link)
    state = State.load()
    if not (name or token in state.me or _interactive()):
        raise CliError("Which member are you?", f"Add your name: tricount join {token} --as NAME")
    with _working("Joining"):
        api = connect()
        tricount = api.join_tricount(token)
    state.current = token
    state.save()
    people = len(_members(tricount))
    render.done(
        f"Joined {render.clean(tricount.title)} · {tricount.currency} · "
        f"{people} member{'' if people == 1 else 's'}"
    )
    me = _identify(state, tricount, name)
    render.note(f"You are {render.clean(me.display_name)}")


@app.command()
def use(
    name: Annotated[
        Optional[str], typer.Argument(metavar="NAME", help="Its name, or part of it.")
    ] = None,
    member: Annotated[
        Optional[str], typer.Option("--as", metavar="NAME", help="Which member you are.")
    ] = None,
) -> None:
    """Switch to another tricount."""
    state = State.load()
    if not (name or _interactive()):
        raise CliError("Which tricount?", "Name one: tricount use NAME")
    with _working("Loading"):
        api = connect()
        joined = [t for t in api.list_tricounts() if not t.is_archived]
    if not joined:
        raise CliError("You haven't joined any tricount yet", "Start with: tricount join LINK")
    if name:
        tricount = find(name, [(render.clean(t.title), t) for t in joined], "tricount")
    else:
        joined.sort(key=lambda t: t.public_identifier_token != state.current)
        width = max(len(render.clean(t.title)) for t in joined)
        tricount = _choose(
            "Switch to",
            [
                (
                    f"{render.clean(t.title):<{width}}   {t.currency}   {len(_members(t))} members",
                    t,
                )
                for t in joined
            ],
            "Name one: tricount use NAME",
        )
    _identify(state, tricount, member)
    state.current = tricount.public_identifier_token
    state.save()
    render.done(f"Now using {render.clean(tricount.title)}")


@app.command()
def add(
    amount: Annotated[str, typer.Argument(metavar="AMOUNT", help="How much, like 42.50.")],
    what: Annotated[
        list[str], typer.Argument(metavar="WHAT", help="What it was for. No quotes needed.")
    ],
    by: Annotated[
        Optional[str], typer.Option(metavar="NAME", help="Who paid. Default: you.")
    ] = None,
    among: Annotated[
        Optional[str],
        typer.Option("--for", metavar="NAMES", help="Who shares it, like alex,bob. Default: all."),
    ] = None,
    on: Annotated[
        Optional[str],
        typer.Option(metavar="DAY", help="yesterday, a weekday, or 2026-12-18. Default: today."),
    ] = None,
    category: Annotated[
        Optional[str],
        typer.Option(
            "--category", "-c", metavar="CATEGORY", help="Like food, transport or groceries."
        ),
    ] = None,
    where: Annotated[
        Optional[str],
        typer.Option("--in", metavar="TRICOUNT", help="Another tricount, just this once."),
    ] = None,
) -> None:
    """Add an expense, split equally."""
    state = State.load()
    day = parse_day(on, datetime.now())
    kind = find_category(category) if category else None
    if not where:
        _current(state)
    with _working("Loading"):
        api = connect()
        token = _pick_tricount(api, where) if where else _current(state)
        tricount = api.get_tricount(token)
    currency = tricount.currency
    total = parse_amount(amount, currency)
    me = tricount.get_member_by_uuid(state.me.get(token, ""))
    if by and by.strip().lower() != "me":
        payer = _person(tricount, by)  # no need to know who the user is
    else:
        payer = me = _identify(state, tricount, None)
    if among:
        named = [_person(tricount, n, me) for n in among.split(",")]
        people = list({m.uuid: m for m in named}.values())
    else:
        people = [m for _, m in _members(tricount)]
    # The payer covers any cent that can't be split.
    people.sort(key=lambda m: m.uuid != payer.uuid)
    shares = split_evenly(total, people)
    description = " ".join(what)
    before = balances(tricount)
    with _working("Adding"):
        entry = api.create_transaction_custom_split(
            tricount,
            description,
            float(total),
            payer,
            [(m, float(share)) for m, share in shares],
            category=kind,
            date=day,
        )
    state.added.append({"token": token, "id": entry, "description": description})
    state.save()

    def called(member: Member) -> str:
        return "you" if me and member.uuid == me.uuid else render.clean(member.display_name)

    if among:
        split = "for " + ", ".join(called(m) for m in people)
    else:
        split = f"split {len(people)} ways" if len(people) > 1 else "not split"
    place = f" in {render.clean(tricount.title)}" if where else ""
    render.done(
        f"{render.clean(description)} · {money(total, currency)} · paid by {called(payer)}, {split}{place}"
    )
    if me:
        mine = before.get(me.uuid, Decimal(0))
        mine += total if payer.uuid == me.uuid else 0
        mine -= sum(share for m, share in shares if m.uuid == me.uuid)
        render.note(f"{render.position(mine, currency)} · undo with: tricount undo")
    else:
        render.note("Undo with: tricount undo")


@app.command()
def undo() -> None:
    """Remove the last expense you added here."""
    state = State.load()
    if not state.added:
        raise CliError("Nothing to undo", "Only expenses added with this command can be undone.")
    last = state.added[-1]
    with _working("Removing"):
        api = connect()
        tricount = api.get_tricount(last["token"])
        entry = next((t for t in tricount.transactions if t.id == last["id"]), None)
        if entry:
            api.delete_transaction(tricount, last["id"])
    state.added.pop()
    state.save()
    name = render.clean(entry.description if entry else last["description"])
    title = render.clean(tricount.title)
    if entry:
        render.done(f"Removed {name} from {title}")
    else:
        render.note(f"{name} was already gone from {title}")


def _explain(e: Exception) -> tuple[str, str | None]:
    if isinstance(e, CredentialsNotReusableError):
        return "These credentials can't log in any more", (
            "Remove credentials.json from the tricount config folder, then join again."
        )
    if isinstance(e, requests.HTTPError) and e.response is not None:
        try:
            reason = str(e.response.json()["Error"][0]["error_description"])
        except (ValueError, LookupError, TypeError):
            reason = e.response.reason
        code = e.response.status_code
        hint = "Too many requests. Wait a few minutes." if code == 429 else None
        return f"Tricount said no (HTTP {code}): {reason}", hint
    if isinstance(e, requests.RequestException):
        return "Can't reach Tricount", "Check your connection and try again."
    return str(e), None


def run() -> None:
    try:
        app(prog_name="tricount")
    except CliError as e:
        render.error(str(e), e.hint)
    except (requests.RequestException, OSError, RuntimeError) as e:
        render.error(*_explain(e))
    sys.exit(1)
