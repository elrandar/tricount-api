import json
import stat
import sys
from datetime import datetime
from decimal import Decimal

import pytest
import requests

pytest.importorskip("typer")

from tricount.cli import app, main
from tricount.cli.errors import CliError
from tricount.cli.match import find, parse_day, token_from
from tricount.cli.money import balances, parse_amount, split_evenly
from tricount.cli.state import State, connect
from tricount.client import (
    Allocation,
    Amount,
    Category,
    Member,
    Transaction,
    TransactionType,
    Tricount,
)


def entry(id, what, amount, payer, shares, kind=TransactionType.NORMAL):
    return Transaction(
        id=id,
        uuid=str(id),
        description=what,
        amount=Amount(str(amount), "JPY"),
        membership_uuid_owner=payer,
        allocations=[
            Allocation(membership_uuid=m, amount=Amount(str(v), "JPY")) for m, v in shares.items()
        ],
        date=f"2026-12-{10 + id} 10:00:00",
        transaction_type=kind,
    )


class FakeAPI:
    def __init__(self):
        self.linked = None
        self.created = []
        self.joined = False
        self.trip = Tricount(
            id=1,
            uuid="t",
            title="Tokyo trip",
            description="",
            currency="JPY",
            public_identifier_token="tABC",
            members=[Member(1, "a", "Alex"), Member(2, "b", "Bob"), Member(3, "c", "Chloé")],
            transactions=[
                entry(1, "Taxi", -2400, "c", {"a": -800, "b": -800, "c": -800}),
                entry(2, "Hotel", -48000, "b", {"a": -16000, "b": -16000, "c": -16000}),
                entry(3, "Ramen", -3600, "a", {"a": -1200, "b": -1200, "c": -1200}),
            ],
        )

    def get_tricount(self, token):
        return self.trip

    def join_tricount(self, token):
        self.joined = True
        return self.trip

    def list_tricounts(self):
        return [self.trip]

    def link_to_member(self, tricount, member):
        self.linked = member.uuid

    def create_transaction_custom_split(self, tricount, what, amount, payer, shares, **extra):
        self.created.append((what, amount, payer.uuid, {m.uuid: v for m, v in shares}, extra))
        id = 10 + len(self.created)
        tricount.transactions.append(entry(id, what, -amount, payer.uuid, {}))
        return id

    def delete_transaction(self, tricount, id):
        tricount.transactions = [t for t in tricount.transactions if t.id != id]


@pytest.fixture
def api(monkeypatch, tmp_path):
    fake = FakeAPI()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(app, "connect", lambda: fake)
    return fake


@pytest.fixture
def cli(api, monkeypatch, capsys):
    """Run a command without a terminal, as a script would."""

    def call(*args):
        monkeypatch.setattr(sys, "argv", ["tricount", *args])
        with pytest.raises(SystemExit) as e:
            main()
        out = capsys.readouterr()
        return e.value.code or 0, out.out, out.err

    return call


def test_whole_flow_without_a_terminal(api, cli):
    assert cli("join", "https://tricount.com/tABC", "--as", "alex")[0] == 0
    assert State.load().me == {"tABC": "a"}
    assert api.linked is None  # linking would rename another member
    code, out, _ = cli()
    assert code == 0
    assert "Tokyo trip" in out and "3 expenses · ¥54,000" in out
    assert "+30,000" in out and "−14,400" in out and "−15,600" in out
    code, out, _ = cli("add", "4200", "Late", "izakaya", "-c", "food")
    assert code == 0
    assert "Late izakaya · ¥4,200 · paid by you, split 3 ways" in out
    assert "You owe ¥11,600" in out
    what, amount, payer, shares, extra = api.created[0]
    assert (what, amount, payer) == ("Late izakaya", 4200, "a")
    assert shares == {"a": 1400, "b": 1400, "c": 1400}
    assert extra["category"] is Category.FOOD_AND_DRINK
    assert "Removed Late izakaya" in cli("undo")[1]
    assert len(api.trip.transactions) == 3
    assert cli("undo")[0] == 1


def test_join_without_a_terminal_needs_a_name_first(api, cli):
    code, _, err = cli("join", "tABC")
    assert code == 1 and "--as NAME" in err
    assert not api.joined


def test_use_without_a_terminal(api, cli):
    assert "tricount use NAME" in cli("use")[2]
    assert cli("use", "tokyo")[0] == 1  # who are you?
    assert State.load().current is None
    assert cli("use", "tokyo", "--as", "bob")[0] == 0
    assert State.load().me == {"tABC": "b"}


def test_add_elsewhere_with_everything_given(api, cli):
    args = ("add", "1000", "Tea", "--in", "tokyo", "--by", "bob", "--for", "alex,bob,chloé")
    assert cli(*args, "--on", "2026-12-18")[0] == 0
    _, _, payer, shares, extra = api.created[0]
    assert payer == "b"
    assert shares == {"b": 334, "a": 333, "c": 333}
    assert extra["date"] == datetime(2026, 12, 18, 12)


@pytest.mark.parametrize(
    "args",
    [
        ("add", "4200", "Tea", "--by", "bbo"),
        ("add", "4200", "Tea", "--for", "nobody"),
        ("add", "4200", "Tea", "--on", "someday"),
        ("add", "4200", "Tea", "-c", "xyz"),
        ("add", "42.5", "Tea"),
        ("add", "0", "Tea"),
        ("add", "nan", "Tea"),
    ],
)
def test_mistakes_add_nothing(api, cli, args):
    cli("join", "tABC", "--as", "alex")
    code, out, err = cli(*args)
    assert code == 1 and not out and err.startswith("✗ ")
    assert not api.created


def test_suggests_the_right_name(api, cli):
    cli("join", "tABC", "--as", "alex")
    err = cli("add", "4200", "Tea", "--by", "bbo")[2]
    assert 'No member called "bbo" in Tokyo trip' in err and "Did you mean Bob?" in err


def test_other_peoples_text_is_harmless(api, cli):
    cli("join", "tABC", "--as", "alex")
    api.trip.title = "Trip [/oops]\x1b[2J"
    api.trip.transactions[0].description = "[red]Taxi[/red]\nfake"
    code, out, _ = cli()
    assert code == 0
    assert "\x1b" not in out and "Trip [/oops]" in out and "[red]Taxi[/red] fake" in out


def test_tricount_errors_are_readable(api, cli, monkeypatch):
    cli("join", "tABC", "--as", "alex")
    response = requests.Response()
    response.status_code = 422
    response._content = b'{"Error":[{"error_description":"Invalid client request."}]}'

    def fail():
        raise requests.HTTPError(response=response)

    monkeypatch.setattr(app, "connect", fail)
    assert "HTTP 422): Invalid client request." in cli()[2]


@pytest.mark.parametrize("amount, people", [("100.00", 3), ("0.01", 2), ("1000", 7)])
def test_shares_add_up(amount, people):
    shares = [s for _, s in split_evenly(Decimal(amount), range(people))]
    assert sum(shares) == Decimal(amount)
    assert max(shares) - min(shares) <= Decimal(1).scaleb(Decimal(amount).as_tuple().exponent)


def test_balances_with_repayment_and_income(api):
    api.trip.transactions = [
        entry(1, "Repaid", 500, "a", {"b": 500, "a": 0}, TransactionType.BALANCE),
        entry(2, "Refund", 300, "a", {"a": 100, "b": 100, "c": 100}, TransactionType.INCOME),
    ]
    # Alex paid Bob 500, then received 300 of which 200 belongs to the others.
    assert balances(api.trip) == {"a": 300, "b": -400, "c": 100}


def test_parsing():
    assert parse_amount("42.5", "EUR") == Decimal("42.50")
    for link in ("tABC", "https://tricount.com/tABC", "tricount.com/en/tABC/", "x.com/tABC?a=1"):
        assert token_from(link) == "tABC"
    with pytest.raises(CliError):
        token_from("https://example.com/")
    tuesday = datetime(2026, 12, 22, 9)
    assert parse_day("monday", tuesday).day == 21
    assert parse_day("tuesday", tuesday).day == 15
    assert parse_day("yesterday", tuesday).day == 21
    with pytest.raises(CliError, match="several"):
        find("an", [("Ana", 1), ("Andy", 2)], "member")


class FakeServer:
    """Answers like Tricount: one valid session token at a time."""

    def __init__(self):
        self.logins = 0
        self.valid = None

    def send(self, session, request, **kwargs):
        response = requests.Response()
        response.request, response.url, response.status_code = request, request.url, 200
        sent = request.headers.get("X-Bunq-Client-Authentication")
        body = {"Response": []}
        if request.url.endswith("/session-registry-installation"):
            assert sent == ("device" if self.logins else None)
            self.logins += 1
            self.valid = f"session-{self.logins}"
            body["Response"] = [
                {"Token": {"token": self.valid}},
                {"UserPerson": {"id": 7}},
                {"TokenDevice": {"token": "device"}},
            ]
        elif sent != self.valid:
            response.status_code = 403
            body = {"Error": [{"error_description": "Insufficient authentication."}]}
        response._content = json.dumps(body).encode()
        return response


def test_session_is_reused_and_renewed(monkeypatch, tmp_path):
    server = FakeServer()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(requests.Session, "send", lambda s, r, **k: server.send(s, r, **k))
    for _ in range(5):
        assert connect().list_tricounts() == []
    assert server.logins == 1
    server.valid = "expired"
    for _ in range(3):
        assert connect().list_tricounts() == []
    assert server.logins == 2
    if sys.platform != "win32":
        for path in (tmp_path / "tricount").iterdir():
            assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_missing_packages_explain_themselves(monkeypatch):
    monkeypatch.setitem(sys.modules, "typer", None)
    monkeypatch.delitem(sys.modules, "tricount.cli.app")
    with pytest.raises(SystemExit, match=r"tricount-api\[cli\]"):
        main()
