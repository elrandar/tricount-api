"""The commands."""

from __future__ import annotations

import io
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Optional, TypeVar

import requests
import typer
from urllib3.exceptions import ProtocolError

from tricount import __version__
from tricount.cli import render
from tricount.cli.errors import CliError
from tricount.cli.export import active, entry, plain, print_json, print_rows, to_csv, to_json
from tricount.cli.match import find, find_category, parse_day, token_from
from tricount.cli.money import balances, money, parse_amount, settle, split
from tricount.cli.state import State, connect
from tricount.client import CredentialsNotReusableError, Member, Tricount, TricountAPI

T = TypeVar("T")

ISSUES = "https://github.com/elrandar/tricount-api/issues"

app = typer.Typer(
    help="Split expenses from your terminal. Run it alone to see the current tricount.",
    epilog="Unofficial: not affiliated with Tricount or bunq.",
    pretty_exceptions_enable=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)
members = typer.Typer(help="Add, rename or remove members, for everybody.", no_args_is_help=True)
app.add_typer(members, name="member")


def _filled(param: typer.CallbackParam, value: Optional[str]) -> Optional[str]:
    """Refuse --for "": a script's unset variable must not mean everybody."""
    if value is not None and not value.strip():
        name = param.opts[0] if param.opts[0].startswith("-") else param.metavar
        raise CliError(f"{name} is empty", "Give it a value, or leave it out.")
    return value


In = Annotated[
    Optional[str],
    typer.Option(
        "--in", metavar="TRICOUNT", callback=_filled, help="Another tricount, just this once."
    ),
]
Json = Annotated[bool, typer.Option("--json", help="Print JSON.")]
On = Annotated[
    Optional[str],
    typer.Option(
        metavar="DAY",
        callback=_filled,
        help="yesterday, a weekday, or 2026-12-18. Default: today.",
    ),
]
As = Annotated[
    Optional[str],
    typer.Option("--as", metavar="NAME", callback=_filled, help="Which member you are."),
]
By = Annotated[
    Optional[str],
    typer.Option("--by", metavar="NAME", callback=_filled, help="Who paid. Default: you."),
]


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
    where = f" in {render.clean(tricount.title)}"
    if name.strip().lower() == "me":
        if me and me.status == "ACTIVE":
            return me
        # Never search for it as a name: it is a part of James.
        raise CliError(
            f"I don't know which member you are{where}",
            f"Tell me with: tricount join {tricount.public_identifier_token} --as NAME",
        )
    members = _members(tricount)
    return find(name, members, "member", where, codes=[m.uuid for _, m in members])


def _find_tricount(name: str, joined: Sequence[Tricount]) -> Tricount:
    if not joined:
        raise CliError("You haven't joined any tricount yet", "Start with: tricount join LINK")
    options = [(render.clean(t.title), t) for t in joined]
    return find(name, options, "tricount", codes=[t.public_identifier_token for t in joined])


def _pick_tricount(api: TricountAPI, name: str) -> str:
    return _find_tricount(name, api.list_tricounts()).public_identifier_token


def _identify(api: TricountAPI, state: State, tricount: Tricount, name: str | None) -> Member:
    """
    Find out who the user is, and remember it here and on Tricount.

    Tricount links every new account to the first member, so its answer can't be
    trusted. Left uncorrected, others see the user's changes under that name.
    """
    token = tricount.public_identifier_token
    known = tricount.get_member_by_uuid(state.me.get(token, ""))
    if known and known.status == "ACTIVE" and not name:
        # Only some requests tell who is linked. Without an answer, assume it is right.
        if tricount.membership_uuid_active:
            _link(api, tricount, known)
        return known
    if name:
        me = _person(tricount, name)
    else:
        me = _choose(
            "Which one are you?",
            _members(tricount),
            f"Tell me with: tricount join {token} --as NAME",
        )
    with state.change():
        state.me[token] = me.uuid
    _link(api, tricount, me)
    return me


def _link(api: TricountAPI, tricount: Tricount, me: Member) -> None:
    """Tell Tricount who the user is. Everything else works without, so never fail."""
    if tricount.membership_uuid_active == me.uuid:
        return
    try:
        with _working("Linking"):
            api.link_to_member(tricount, me)
    except (requests.RequestException, RuntimeError) as e:
        render.warn(
            f"Others may see your changes under another name: {_explain(e)[0]}",
            f"Try again with: tricount join {tricount.public_identifier_token}",
        )


def _current(state: State) -> str:
    if not state.current:
        raise CliError("No tricount selected yet", "Start with: tricount join LINK")
    return state.current


def _open(state: State, where: str | None, change: bool = False) -> tuple[TricountAPI, Tricount]:
    """Log in and fetch the tricount a command is about."""
    if not where:
        _current(state)
    with _working("Loading"):
        api = connect()
        tricount = api.get_tricount(_pick_tricount(api, where) if where else _current(state))
    if change and tricount.is_archived:
        raise CliError(f"{render.clean(tricount.title)} is archived", "Unarchive it in the app.")
    return api, tricount


def _me(state: State, tricount: Tricount) -> Member | None:
    return tricount.get_member_by_uuid(state.me.get(tricount.public_identifier_token, ""))


def _payer(
    api: TricountAPI, state: State, tricount: Tricount, by: str | None
) -> tuple[Member, Member | None]:
    """Who pays, and who the user is if that is known."""
    if by and by.strip().lower() != "me":
        return _person(tricount, by), _me(state, tricount)
    me = _identify(api, state, tricount, None)
    return me, me


def _remember(state: State, tricount: Tricount, id: int, description: str) -> None:
    token = tricount.public_identifier_token
    with state.change():
        state.added.append({"token": token, "id": id, "description": description})


def _called(member: Member, me: Member | None) -> str:
    return "you" if me and member.uuid == me.uuid else render.clean(member.display_name)


def _confirm(question: str, yes: bool) -> None:
    if yes:
        return
    if not _interactive():
        raise CliError(question, "Confirm with: --yes")
    import questionary

    if not questionary.confirm(question, default=False).unsafe_ask():
        raise typer.Exit(1)


def _version(show: bool) -> None:
    if show:
        typer.echo(f"tricount {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def overview(
    ctx: typer.Context,
    where: In = None,
    as_json: Json = False,
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show the version.")
    ] = False,
) -> None:
    if ctx.invoked_subcommand:
        if where or as_json:
            raise CliError(
                "Put options after the command",
                f"Like: tricount {ctx.invoked_subcommand} --in NAME",
            )
        return
    state = State.load()
    _, tricount = _open(state, where)
    me = _me(state, tricount)
    names = {m.uuid: m.display_name for m in tricount.members}
    values = [(u, v) for u, v in balances(tricount).items()]
    if as_json:
        print_json(
            {
                "title": tricount.title,
                "token": tricount.public_identifier_token,
                "currency": tricount.currency,
                "me": me.display_name if me else None,
                "balances": [
                    {"member": u, "name": names.get(u, ""), "amount": plain(v)} for u, v in values
                ],
            }
        )
    elif render.pretty():
        render.overview(tricount, me.uuid if me else None, active(tricount))
    else:
        print_rows((names.get(u, u), plain(v), tricount.currency) for u, v in values)


@app.command()
def join(
    link: Annotated[
        str, typer.Argument(metavar="LINK", help="Sharing link, or just its last part.")
    ],
    name: As = None,
) -> None:
    """Join a tricount and make it the current one."""
    token = token_from(link)
    state = State.load()
    if not (name or token in state.me or _interactive()):
        raise CliError("Which member are you?", f"Add your name: tricount join {token} --as NAME")
    with _working("Joining"):
        api = connect()
        tricount = api.join_tricount(token)
    with state.change():
        state.current = token
    people = len(_members(tricount))
    render.done(
        f"Joined {render.clean(tricount.title)} · {tricount.currency} · "
        f"{people} member{'' if people == 1 else 's'}"
    )
    me = _identify(api, state, tricount, name)
    render.note(f"You are {render.clean(me.display_name)}")


@app.command()
def use(
    name: Annotated[
        Optional[str],
        typer.Argument(metavar="NAME", callback=_filled, help="Its name, or part of it."),
    ] = None,
    member: As = None,
) -> None:
    """Switch to another tricount."""
    state = State.load()
    if not (name or _interactive()):
        raise CliError("Which tricount?", "Name one: tricount use NAME")
    with _working("Loading"):
        api = connect()
        joined = [t for t in api.list_tricounts() if not t.is_archived]
    if name or not joined:
        tricount = _find_tricount(name or "", joined)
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
    _identify(api, state, tricount, member)
    with state.change():
        state.current = tricount.public_identifier_token
    render.done(f"Now using {render.clean(tricount.title)}")


def _weights(tricount: Tricount, text: str, me: Member | None) -> list[tuple[Member, int]]:
    result = {}
    for part in text.split(","):
        name, _, weight = part.rpartition(":")
        if not (name and weight.strip().isdecimal() and int(weight)):
            raise CliError(f'Can\'t read the share "{part}"', "Try: --split alex:2,bob:1")
        member = _person(tricount, name, me)
        if member.uuid in result:
            raise CliError(f"{render.clean(member.display_name)} is listed twice")
        result[member.uuid] = (member, int(weight))
    return list(result.values())


@app.command()
def add(
    amount: Annotated[str, typer.Argument(metavar="AMOUNT", help="How much, like 42.50.")],
    what: Annotated[
        list[str], typer.Argument(metavar="WHAT", help="What it was for. No quotes needed.")
    ],
    by: By = None,
    among: Annotated[
        Optional[str],
        typer.Option(
            "--for",
            metavar="NAMES",
            callback=_filled,
            help="Who shares it, like alex,bob. Default: all.",
        ),
    ] = None,
    on: On = None,
    category: Annotated[
        Optional[str],
        typer.Option(
            "--category",
            "-c",
            metavar="CATEGORY",
            callback=_filled,
            help="Like food, transport or groceries.",
        ),
    ] = None,
    weights: Annotated[
        Optional[str],
        typer.Option(
            "--split",
            metavar="SHARES",
            callback=_filled,
            help="Uneven shares, like alex:2,bob:1.",
        ),
    ] = None,
    where: In = None,
) -> None:
    """Add an expense. Everybody shares it equally unless you say otherwise."""
    state = State.load()
    day = parse_day(on, datetime.now())
    kind = find_category(category) if category else None
    if among and weights:
        raise CliError("Use either --for or --split, not both")
    description = " ".join(what)
    if not description.strip():
        raise CliError("What was it for?", "Try: tricount add 42.50 Dinner")
    api, tricount = _open(state, where, change=True)
    currency = tricount.currency
    total = parse_amount(amount, currency)
    payer, me = _payer(api, state, tricount, by)
    if weights:
        people = _weights(tricount, weights, me)
    elif among:
        named = [_person(tricount, n, me) for n in among.split(",")]
        people = [(m, 1) for m in {m.uuid: m for m in named}.values()]
    else:
        people = [(m, 1) for _, m in _members(tricount)]
    # The payer covers any cent that can't be split.
    people.sort(key=lambda person: person[0].uuid != payer.uuid)
    shares = split(total, people)
    before = balances(tricount)
    with _working("Adding"):
        id = api.create_transaction_custom_split(
            tricount,
            description,
            float(total),
            payer,
            [(m, float(share)) for m, share in shares],
            category=kind,
            date=day,
        )
    _remember(state, tricount, id, description)

    if weights:
        divided = ", ".join(f"{_called(m, me)} {money(s, currency)}" for m, s in shares)
    elif among:
        divided = "for " + ", ".join(_called(m, me) for m, _ in shares)
    else:
        divided = f"split {len(shares)} ways" if len(shares) > 1 else "not split"
    place = f" in {render.clean(tricount.title)}" if where else ""
    render.done(
        f"{render.clean(description)} · {money(total, currency)} · paid by {_called(payer, me)}, {divided}{place}"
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
    """Remove the last expense or payment you added here."""
    state = State.load()
    if not state.added:
        raise CliError("Nothing to undo", "Only what you add with this command can be undone.")
    last = state.added[-1]
    label = render.clean(last["description"])

    def forget() -> None:
        with state.change():
            state.added = [e for e in state.added if e != last]

    with _working("Logging in"):
        api = connect()
    try:
        with _working("Removing"):
            tricount = api.get_tricount(last["token"])
            found = next((t for t in active(tricount) if t.id == last["id"]), None)
            if found and not tricount.is_archived:
                api.delete_transaction(tricount, last["id"])
    except (requests.HTTPError, RuntimeError) as e:
        if isinstance(e, requests.HTTPError) and (
            e.response is None or e.response.status_code not in {400, 403, 404}
        ):
            raise  # worth trying again, unlike a tricount that is gone
        forget()
        raise CliError(
            f"Can't undo {label}: its tricount is gone or you left it",
            "Skipped it. Run undo again for the one before.",
        ) from e
    forget()
    if found and tricount.is_archived:  # deleted tricounts look archived too
        raise CliError(
            f"Can't undo {label}: {render.clean(tricount.title)} is archived or deleted",
            "Skipped it. Run undo again for the one before.",
        )
    name = render.clean(found.description) if found else label
    title = render.clean(tricount.title)
    if found:
        render.done(f"Removed {name} from {title}")
    else:
        render.note(f"{name} was already gone from {title}")


@app.command()
def log(
    by: Annotated[
        Optional[str],
        typer.Option(metavar="NAME", callback=_filled, help="Only what this member paid."),
    ] = None,
    since: Annotated[
        Optional[str],
        typer.Option(metavar="DAY", callback=_filled, help="From this day on, like monday."),
    ] = None,
    everything: Annotated[bool, typer.Option("--all", "-a", help="More than the last 20.")] = False,
    where: In = None,
    as_json: Json = False,
) -> None:
    """List expenses and payments, newest first."""
    state = State.load()
    start = parse_day(since, datetime.now()).strftime("%Y-%m-%d") if since else ""
    api, tricount = _open(state, where)
    entries = [t for t in active(tricount) if t.date[:10] >= start]
    if by:
        payer, _ = _payer(api, state, tricount, by)
        entries = [t for t in entries if t.membership_uuid_owner == payer.uuid]
    if as_json:
        print_json([entry(tricount, t) for t in entries])
    elif not render.pretty():
        rows = [entry(tricount, t) for t in entries]
        fields = ("id", "date", "type", "description", "amount", "currency", "by", "category")
        print_rows([row[f] for f in fields] for row in rows)
    elif entries:
        render.log(tricount, entries if everything else entries[:20], len(entries))
    else:
        render.note("Nothing found" if by or since else "Nothing here yet")


@app.command("settle")
def settle_up(where: In = None, as_json: Json = False) -> None:
    """Show who should pay whom. Changes nothing."""
    state = State.load()
    _, tricount = _open(state, where)
    plan = settle(balances(tricount))
    names = {m.uuid: m.display_name for m in tricount.members}
    rows = [(names.get(a, a), names.get(b, b), plain(v)) for a, b, v in plan]
    me = _me(state, tricount)
    if as_json:
        print_json(
            [{"from": a, "to": b, "amount": v, "currency": tricount.currency} for a, b, v in rows]
        )
    elif not render.pretty():
        print_rows((*row, tricount.currency) for row in rows)
    elif plan:
        render.payments(tricount, plan, me.uuid if me else None)
        render.note("Paid someone? Record it with: tricount pay NAME AMOUNT")
    else:
        render.done("Everybody is settled up")


@app.command()
def pay(
    to: Annotated[str, typer.Argument(metavar="NAME", help="Who got the money.")],
    amount: Annotated[str, typer.Argument(metavar="AMOUNT", help="How much, like 42.50.")],
    by: By = None,
    on: On = None,
    where: In = None,
) -> None:
    """Record that you paid someone back. Moves no money."""
    state = State.load()
    day = parse_day(on, datetime.now())
    api, tricount = _open(state, where, change=True)
    currency = tricount.currency
    total = parse_amount(amount, currency)
    payer, me = _payer(api, state, tricount, by)
    receiver = _person(tricount, to, me)
    if receiver.uuid == payer.uuid:
        raise CliError("The payer and the receiver are the same person")
    before = balances(tricount)
    with _working("Recording"):
        id = api.create_reimbursement(tricount, payer, receiver, float(total), date=day)
    name = render.clean(receiver.display_name)
    _remember(state, tricount, id, f"payment to {name}")
    who = _called(payer, me)
    render.done(f"{who[0].upper()}{who[1:]} paid {_called(receiver, me)} {money(total, currency)}")
    if me:
        mine = before.get(me.uuid, Decimal(0))
        mine += total if payer.uuid == me.uuid else -total if receiver.uuid == me.uuid else 0
        render.note(f"{render.position(mine, currency)} · undo with: tricount undo")
    else:
        render.note("Undo with: tricount undo")


@app.command("list")
def list_all(as_json: Json = False) -> None:
    """List your tricounts."""
    state = State.load()
    with _working("Loading"):
        joined = connect().list_tricounts()
    joined.sort(key=lambda t: (t.is_archived, t.title.casefold()))
    fields = ("token", "title", "currency", "members", "archived", "current")
    rows = [
        (
            t.public_identifier_token,
            t.title,
            t.currency,
            len(_members(t)),
            t.is_archived,
            t.public_identifier_token == state.current,
        )
        for t in joined
    ]
    if as_json:
        print_json([dict(zip(fields, row, strict=True)) for row in rows])
    elif not render.pretty():
        print_rows(rows)
    elif joined:
        render.tricounts(joined, state.current)
    else:
        render.note("No tricounts yet. Start with: tricount join LINK")


@app.command()
def new(
    title: Annotated[list[str], typer.Argument(metavar="TITLE", help="No quotes needed.")],
    currency: Annotated[
        str, typer.Option("--currency", "-c", metavar="CODE", help="Like EUR or JPY.")
    ],
    name: Annotated[str, typer.Option("--as", metavar="NAME", help="Your name in it.")],
    others: Annotated[
        Optional[str],
        typer.Option(
            "--with", metavar="NAMES", callback=_filled, help="Everybody else: bob,chloé."
        ),
    ] = None,
) -> None:
    """Create a tricount and make it the current one."""
    state = State.load()
    code = currency.strip().upper()
    if not (len(code) == 3 and code.isascii() and code.isalpha()):
        raise CliError(f'"{currency}" is not a currency code', "Use three letters, like EUR")
    names = _new_names([name, *(others.split(",") if others else [])], [])
    full_title = " ".join(title)
    if not full_title.strip():
        raise CliError("The title is empty", "Try: tricount new Ski trip -c EUR --as Alex")
    with _working("Creating"):
        api = connect()
        id = api.create_tricount(full_title, code)
        try:
            tricount = api.get_tricount_by_id(id)
        except (requests.RequestException, RuntimeError) as e:
            raise CliError(
                f"Created {render.clean(full_title)}, but couldn't open it: {_explain(e)[0]}",
                "Don't create it again. Find it with: tricount list",
            ) from e
        token, first = tricount.public_identifier_token, tricount.members[0]
        with state.change():
            state.current = token
            state.me[token] = first.uuid
        try:
            if names[1:]:  # names the first member in the same request
                me = replace(first, display_name=names[0])
                api.add_members(replace(tricount, members=[me]), names[1:])
            else:
                api.rename_member(tricount, first, names[0])
        except requests.RequestException as e:
            raise CliError(
                f"Created {render.clean(full_title)}, but couldn't set its members: "
                f"{_explain(e)[0]}",
                "Don't create it again. It is the current tricount: "
                "finish it with tricount member rename and tricount member add.",
            ) from e
    render.done(f"Created {render.clean(tricount.title)} · {code} · {', '.join(names)}")
    render.note(f"Share it: https://tricount.com/{token}")


@app.command()
def export(
    file: Annotated[
        Path, typer.Argument(metavar="FILE", help="Ending in .csv or .json, or - to print CSV.")
    ],
    force: Annotated[bool, typer.Option("--force", "-f", help="Replace an existing file.")] = False,
    where: In = None,
) -> None:
    """Save everything to a CSV or JSON file."""
    kind = ".csv" if str(file) == "-" else file.suffix.lower()
    if kind not in {".csv", ".json"}:
        raise CliError(f"Can't tell the format of {file}", "Name it .csv or .json")
    if file.exists() and not force:
        raise CliError(f"{file} already exists", "Replace it with: --force")
    _, tricount = _open(State.load(), where)
    if str(file) == "-":
        print(to_csv(tricount, printed=True), end="")
        return
    text = to_csv(tricount) if kind == ".csv" else to_json(tricount)
    # Excel needs the byte order mark to read accents; "x" never replaces a file.
    encoding = "utf-8-sig" if kind == ".csv" else "utf-8"
    with open(file, "w" if force else "x", encoding=encoding, newline="") as f:
        f.write(text)
    render.done(f"Saved {len(active(tricount))} entries to {file}")


@app.command()
def leave(
    name: Annotated[str, typer.Argument(metavar="NAME", help="Its name, or part of it.")],
) -> None:
    """Take a tricount off your list. Others keep it, and you can join again."""
    state = State.load()
    with _working("Loading"):
        api = connect()
        tricount = api.get_tricount(_pick_tricount(api, name))
        api.leave_tricount(tricount)
    token = tricount.public_identifier_token
    with state.change():
        state.me.pop(token, None)
        state.added = [e for e in state.added if e["token"] != token]
        if state.current == token:
            state.current = None
    render.done(f"Left {render.clean(tricount.title)}")
    render.note(f"Join again with: tricount join {token}")


def _new_names(names: Sequence[str], taken: Sequence[str]) -> list[str]:
    result = [render.clean(n) for n in names]
    seen = {n.casefold() for n in taken}
    for n in result:
        if not n:
            raise CliError("A name is empty")
        if n.casefold() in seen:
            raise CliError(f"There is already a {n}")
        seen.add(n.casefold())
    return result


def _active_only(tricount: Tricount) -> Tricount:
    """The library sends every member back as active, which would revive removed ones."""
    return replace(tricount, members=[m for _, m in _members(tricount)])


@members.command("add")
def member_add(
    names: Annotated[list[str], typer.Argument(metavar="NAME", help="One or more names.")],
    where: In = None,
) -> None:
    """Add members."""
    api, tricount = _open(State.load(), where, change=True)
    added = _new_names(names, [n for n, _ in _members(tricount)])
    with _working("Adding"):
        api.add_members(_active_only(tricount), added)
    render.done(f"Added {', '.join(added)} to {render.clean(tricount.title)}")


@members.command("rename")
def member_rename(
    name: Annotated[str, typer.Argument(metavar="NAME")],
    to: Annotated[str, typer.Argument(metavar="NEW")],
    where: In = None,
) -> None:
    """Rename a member."""
    state = State.load()
    api, tricount = _open(state, where, change=True)
    member = _person(tricount, name, _me(state, tricount))
    others = [n for n, m in _members(tricount) if m.uuid != member.uuid]
    new_name = _new_names([to], others)[0]
    with _working("Renaming"):
        api.rename_member(_active_only(tricount), member, new_name)
    render.done(f"{render.clean(member.display_name)} is now {new_name}")


@members.command("remove")
def member_remove(
    name: Annotated[str, typer.Argument(metavar="NAME")],
    where: In = None,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Don't ask first.")] = False,
) -> None:
    """Remove a member who has no expenses."""
    state = State.load()
    api, tricount = _open(state, where, change=True)
    member = _person(tricount, name, _me(state, tricount))
    who, title = render.clean(member.display_name), render.clean(tricount.title)
    used = sum(
        t.membership_uuid_owner == member.uuid
        or any(a.membership_uuid == member.uuid and Decimal(a.amount.value) for a in t.allocations)
        for t in active(tricount)
    )
    if used:  # Tricount answers OK to this, but keeps the member
        raise CliError(
            f"{who} is part of {used} {'entry' if used == 1 else 'entries'} in {title}",
            "Tricount only removes members who have none.",
        )
    _confirm(f"Remove {who} from {title} for everybody?", yes)
    with _working("Removing"):
        api.delete_member(_active_only(tricount), member)
        left = api.get_tricount(tricount.public_identifier_token).get_member_by_uuid(member.uuid)
    if left and left.status == "ACTIVE":
        raise CliError(f"Tricount kept {who} in {title}")
    render.done(f"Removed {who} from {title}")


def _may_have_worked(e: requests.RequestException) -> bool:
    """Whether a change was sent without a clear answer, so repeating it could do it twice."""
    request = e.request
    if request is None or request.method == "GET" or "session-registry" in str(request.url):
        return False
    if isinstance(e, requests.HTTPError):
        return e.response is not None and e.response.status_code >= 500
    dropped = bool(e.args) and isinstance(e.args[0], ProtocolError)
    return isinstance(e, requests.ReadTimeout) or dropped


def _explain(e: Exception) -> tuple[str, str | None]:
    unsure = isinstance(e, requests.RequestException) and _may_have_worked(e)
    check = "It may have worked anyway. Check before trying again: tricount log"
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
        if unsure:
            hint = check
        return f"Tricount said no (HTTP {code}): {reason}", hint
    if unsure:
        return "Tricount didn't answer", check
    if isinstance(e, requests.RequestException):
        return "Can't reach Tricount", "Check your connection and try again."
    if isinstance(e, (OSError, RuntimeError)):
        return str(e), None
    return f"Something unexpected happened: {type(e).__name__}: {e}", f"Please report it: {ISSUES}"


def run() -> None:
    for stream in (sys.stdout, sys.stderr):
        # Windows can't write every name to a file or pipe in its default encoding.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    try:
        app(prog_name="tricount")
    except CliError as e:
        render.error(str(e), e.hint)
    except Exception as e:
        render.error(*_explain(e))
    sys.exit(1)
