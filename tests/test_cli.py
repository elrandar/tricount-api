import io
import json
import os
import stat
import subprocess
import sys
import threading
from copy import deepcopy
from datetime import datetime
from decimal import Decimal

import pytest
import requests

pytest.importorskip("typer")

from tricount.cli import app, main, render
from tricount.cli.errors import CliError
from tricount.cli.match import find, parse_day, token_from
from tricount.cli.money import balances, parse_amount, settle, split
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
        self.links = getattr(self, "links", 0) + 1

    def create_transaction_custom_split(self, tricount, what, amount, payer, shares, **extra):
        self.created.append((what, amount, payer.uuid, {m.uuid: v for m, v in shares}, extra))
        id = 10 + len(self.created)
        tricount.transactions.append(entry(id, what, -amount, payer.uuid, {}))
        return id

    def create_reimbursement(self, tricount, payer, receiver, amount, date):
        self.created.append((payer.uuid, receiver.uuid, amount))
        shares = {receiver.uuid: amount, payer.uuid: 0}
        kind = TransactionType.BALANCE
        tricount.transactions.append(entry(15, "Paid", amount, payer.uuid, shares, kind))
        return 15

    def create_tricount(self, title, currency):
        self.trip = Tricount(9, "n", title, "", currency, "tNEW", [Member(9, "n", "someone")])
        return 9

    def get_tricount_by_id(self, id):
        return self.trip

    def leave_tricount(self, tricount):
        self.joined = False

    def add_members(self, tricount, names):
        self.sent = [m.uuid for m in tricount.members]
        for m in tricount.members:
            self.rename_member(tricount, m, m.display_name)
        self.trip.members += [Member(0, n, n) for n in names]

    def rename_member(self, tricount, member, name):
        next(m for m in self.trip.members if m.uuid == member.uuid).display_name = name

    def delete_member(self, tricount, member):
        next(m for m in self.trip.members if m.uuid == member.uuid).status = "DELETED"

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


@pytest.fixture
def pretty(monkeypatch):
    monkeypatch.setattr(render, "pretty", lambda: True)


def test_whole_flow_without_prompts(api, cli, pretty):
    assert cli("join", "https://tricount.com/tABC", "--as", "alex")[0] == 0
    assert State.load().me == {"tABC": "a"}
    assert api.linked == "a"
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


def test_join_links_the_right_member(api, cli):
    api.trip.membership_uuid_active = "a"  # as Tricount does for every new account
    cli("join", "tABC", "--as", "bob")
    assert api.linked == "b"


def test_joining_again_repairs_a_wrong_link_only(api, cli):
    cli("join", "tABC", "--as", "bob")
    api.trip.membership_uuid_active = "a"  # left by version 0.2.0
    assert cli("join", "tABC")[0] == 0
    assert (api.linked, api.links) == ("b", 2)
    api.trip.membership_uuid_active = "b"
    cli("join", "tABC")
    cli("use", "tokyo")
    cli("add", "1000", "Tea")
    assert api.links == 2


def test_switching_repairs_a_wrong_link(api, cli):
    cli("join", "tABC", "--as", "bob")
    api.trip.membership_uuid_active, api.linked = "a", None
    assert cli("use", "tokyo")[0] == 0
    assert api.linked == "b"


@pytest.mark.parametrize("error", [requests.ConnectionError(), RuntimeError("No tricount found")])
def test_joining_works_when_linking_fails(api, cli, monkeypatch, error):
    def fail(tricount, member):
        raise error

    monkeypatch.setattr(api, "link_to_member", fail)
    code, out, err = cli("join", "tABC", "--as", "bob")
    assert code == 0 and "You are Bob" in out
    assert "under another name" in err and "tricount join tABC" in err
    assert State.load().me == {"tABC": "b"}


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


def test_other_peoples_text_is_harmless(api, cli, pretty):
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
    shares = [s for _, s in split(Decimal(amount), [(i, 1) for i in range(people)])]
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


@pytest.fixture
def alex(cli):
    cli("join", "tABC", "--as", "alex")


def test_piped_output_is_tab_separated(api, cli, alex):
    assert cli()[1] == "Alex\t-14400\tJPY\nBob\t30000\tJPY\nChloé\t-15600\tJPY\n"
    assert cli("settle")[1] == "Chloé\tBob\t15600\tJPY\nAlex\tBob\t14400\tJPY\n"
    assert cli("list")[1] == "tABC\tTokyo trip\tJPY\t3\tFalse\tTrue\n"
    api.trip.transactions[2].description = "a\tb\nc"
    first = cli("log")[1].splitlines()[0].split("\t")
    assert first == ["3", "2026-12-13 10:00:00", "expense", "a b c", "3600", "JPY", "Alex", ""]


def test_json(api, cli, alex):
    data = json.loads(cli("--json")[1])
    assert data["me"] == "Alex" and data["balances"] == [
        {"member": "a", "name": "Alex", "amount": -14400},
        {"member": "b", "name": "Bob", "amount": 30000},
        {"member": "c", "name": "Chloé", "amount": -15600},
    ]
    assert json.loads(cli("settle", "--json")[1])[0]["amount"] == 15600
    assert json.loads(cli("list", "--json")[1])[0]["current"] is True
    ramen = json.loads(cli("log", "--json", "--by", "me")[1])
    assert [e["description"] for e in ramen] == ["Ramen"]
    assert [(s["name"], s["amount"]) for s in ramen[0]["shares"]] == [
        ("Alex", 1200),
        ("Bob", 1200),
        ("Chloé", 1200),
    ]


def test_log_filters(api, cli, alex, pretty):
    assert "Hotel" in cli("log", "--since", "2026-12-12")[1]
    assert "Taxi" not in cli("log", "--since", "2026-12-12")[1]
    assert "Nothing found" in cli("log", "--since", "2026-12-20")[1]
    api.trip.transactions *= 10
    assert "20 of 30" in cli("log")[1]
    assert cli("log", "--all")[1].count("Hotel") == 10


def test_settle_clears_everything(api, cli, alex, pretty):
    out = cli("settle")[1]
    assert "¥15,600" in out and "¥14,400" in out
    values = {"a": Decimal(-7), "b": Decimal(-3), "c": Decimal(4), "d": Decimal(6), "e": Decimal(0)}
    for payer, receiver, amount in settle(values):
        values[payer] += amount
        values[receiver] -= amount
    assert not any(values.values())


def test_pay_and_undo(api, cli, alex):
    code, out, _ = cli("pay", "bob", "14400")
    assert code == 0 and "You paid Bob ¥14,400" in out and "all settled up" in out
    assert api.created == [("a", "b", 14400)]
    assert "Removed" in cli("undo")[1]
    assert "Bob paid you" in cli("pay", "me", "100", "--by", "bob")[1]
    assert cli("pay", "me", "100")[0] == 1


def test_uneven_split(api, cli, alex):
    out = cli("add", "1000", "Hotel", "--split", "alex:2,bob:1")[1]
    assert api.created[0][3] == {"a": 667, "b": 333}
    assert "you ¥667, Bob ¥333" in out
    for bad in ("alex", "alex:0", "alex:x", "alex:1,me:2", "zed:1"):
        assert cli("add", "1000", "Hotel", "--split", bad)[0] == 1
    assert cli("add", "1000", "Hotel", "--split", "alex:1", "--for", "bob")[0] == 1
    assert len(api.created) == 1


def test_new_and_leave(api, cli):
    assert cli("new", "Ski", "trip", "-c", "euro", "--as", "Alex")[0] == 1
    assert cli("new", "Ski", "-c", "eur", "--as", "Alex", "--with", "Bob,bob")[0] == 1
    code, out, _ = cli("new", "Ski", "trip", "-c", "eur", "--as", "Alex", "--with", "Bob, Chloé")
    assert code == 0 and "Ski trip · EUR · Alex, Bob, Chloé" in out
    assert "https://tricount.com/tNEW" in out
    assert [m.display_name for m in api.trip.members] == ["Alex", "Bob", "Chloé"]
    assert State.load().me == {"tNEW": "n"}
    assert cli("leave", "ski")[0] == 0
    assert State.load().current is None


def test_members(api, cli, alex):
    assert "part of 3 entries" in cli("member", "remove", "chloé", "--yes")[2]
    api.trip.transactions = []
    assert "--yes" in cli("member", "remove", "chloé")[2]
    assert cli("member", "remove", "chloé", "--yes")[0] == 0
    assert cli("member", "add", "Bob")[0] == 1
    assert cli("member", "add", "Dan", "Eve")[0] == 0
    assert api.sent == ["a", "b"]  # does not bring Chloé back
    assert cli("member", "rename", "bob", "Alex")[0] == 1
    assert cli("member", "rename", "bob", "Robert")[0] == 0
    names = [m.display_name for m in api.trip.members if m.status == "ACTIVE"]
    assert names == ["Alex", "Robert", "Dan", "Eve"]


def test_export(api, cli, alex, tmp_path):
    api.trip.transactions[0].description = "=1+1"
    path = tmp_path / "trip.csv"
    assert cli("export", str(path))[0] == 0
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    assert lines[0] == "date,type,description,amount,currency,by,category,Alex,Bob,Chloé"
    assert lines[1] == "2026-12-11 10:00:00,expense,'=1+1,2400,JPY,Chloé,,800,800,800"
    assert cli("export", str(path))[0] == 1
    assert cli("export", str(path), "--force")[0] == 0
    assert cli("export", str(tmp_path / "x.pdf"))[0] == 1
    assert cli("export", str(tmp_path / "x.json"))[0] == 0
    assert json.loads((tmp_path / "x.json").read_text())["title"] == "Tokyo trip"
    assert cli("export", "-")[1].startswith("date,type")


def test_archived_is_read_only(api, cli, alex):
    api.trip.status = "READ_ONLY"
    assert "archived" in cli("add", "100", "Tea")[2]
    assert cli("log")[0] == 0


def test_options_before_a_command_are_not_ignored(api, cli, alex):
    assert cli("--in", "home", "add", "100", "Tea")[0] == 1
    assert not api.created


def http_error(code, method="GET", url="https://api/registry"):
    response = requests.Response()
    response.status_code, response.reason = code, "Reason"
    return requests.HTTPError(response=response, request=requests.Request(method, url).prepare())


def test_me_is_never_part_of_a_name(api, cli):
    api.trip.members[1].display_name = "James"
    for args in (
        ("add", "40", "Dinner", "--in", "tokyo", "--by", "alex", "--for", "me,alex"),
        ("member", "rename", "me", "Al", "--in", "tokyo"),
        ("use", "tokyo", "--as", "me"),
    ):
        code, _, err = cli(*args)
        assert code == 1 and "don't know which member you are" in err
    assert not api.created and api.trip.members[1].display_name == "James"


@pytest.mark.parametrize("option", ["--in", "--for", "--by", "--split", "--on", "-c"])
def test_empty_options_are_mistakes(api, cli, alex, option):
    code, _, err = cli("add", "40", "Dinner", option, "")
    assert code == 1 and "is empty" in err
    assert cli("add", "40", "")[0] == 1
    assert not api.created


def test_commands_running_together_keep_each_others_changes(api, cli, alex):
    waiting = State.load()
    cli("add", "20", "Lunch")
    with waiting.change():
        waiting.current = "tXYZ"
    assert State.load().current == "tXYZ"
    assert [e["description"] for e in State.load().added] == ["Lunch"]

    def remember(i):
        state = State.load()
        with state.change():
            state.added.append({"token": "tABC", "id": i, "description": str(i)})

    threads = [threading.Thread(target=remember, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(State.load().added) == 9


@pytest.mark.parametrize("failure", [RuntimeError("No tricount found"), http_error(404)])
def test_undo_skips_a_tricount_that_is_gone(api, cli, alex, monkeypatch, failure):
    cli("add", "20", "Lunch")
    state = State.load()
    with state.change():
        state.added.append({"token": "tGONE", "id": 5, "description": "Gone"})
    fetch = api.get_tricount

    def get(token):
        if token == "tGONE":
            raise failure
        return fetch(token)

    monkeypatch.setattr(api, "get_tricount", get)
    code, _, err = cli("undo")
    assert code == 1 and "Can't undo Gone" in err
    assert "Removed Lunch" in cli("undo")[1]


def test_undo_keeps_the_entry_when_it_can_be_tried_again(api, cli, alex, monkeypatch):
    cli("add", "20", "Lunch")

    def fail(*args):
        raise http_error(429)

    monkeypatch.setattr(api, "get_tricount", fail)
    assert cli("undo")[0] == 1
    assert len(State.load().added) == 1

    def refuse():
        raise http_error(400)

    monkeypatch.setattr(app, "connect", refuse)  # a failed login says nothing about the tricount
    assert cli("undo")[0] == 1
    assert len(State.load().added) == 1


def test_undo_in_an_archived_tricount(api, cli, alex):
    cli("add", "20", "Lunch")
    api.trip.status = "READ_ONLY"
    assert "archived or deleted" in cli("undo")[2]
    assert "Nothing to undo" in cli("undo")[2]
    assert len(api.trip.transactions) == 4


def test_new_says_what_is_left_to_do(api, cli, monkeypatch):
    def fail(*args):
        raise http_error(429, "PUT")

    monkeypatch.setattr(api, "add_members", fail)
    code, _, err = cli("new", "Ski", "-c", "EUR", "--as", "Alex", "--with", "Bob")
    assert code == 1 and "Created Ski, but" in err and "Don't create it again" in err
    assert State.load().current == "tNEW"
    monkeypatch.setattr(api, "get_tricount_by_id", fail)
    assert "Created Ski, but" in cli("new", "Ski", "-c", "EUR", "--as", "Alex")[2]


def test_same_names_are_told_apart_by_code(api, cli, monkeypatch):
    other = deepcopy(api.trip)
    other.public_identifier_token = "tXYZ"
    monkeypatch.setattr(api, "list_tricounts", lambda: [api.trip, other])
    assert "Tokyo trip (tABC), Tokyo trip (tXYZ)" in cli("leave", "tokyo")[2]
    assert cli("use", "tXYZ", "--as", "bob")[0] == 0
    assert State.load().current == "tXYZ"
    api.trip.members[1].display_name = "Alex"
    assert "Alex (a), Alex (b)" in cli("join", "tABC", "--as", "alex")[2]
    assert cli("join", "tABC", "--as", "b")[0] == 0
    assert State.load().me["tABC"] == "b"
    assert len(json.loads(cli("--json")[1])["balances"]) == 3


def test_pipes_stay_plain_with_force_color(monkeypatch):
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    assert not render.pretty()


def test_output_works_in_a_limited_encoding(tmp_path):
    state = tmp_path / "tricount" / "state.json"
    state.parent.mkdir()
    state.write_text("broken")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "XDG_CONFIG_HOME": str(tmp_path)}
    result = subprocess.run(
        [sys.executable, "-m", "tricount.cli", "log"], env=env, capture_output=True
    )
    assert result.returncode == 1
    assert result.stderr.decode("utf-8").startswith("✗ Can't read")


def test_total_counts_edited_expenses(api, cli, alex, pretty):
    api.trip.transactions[0].amount = Amount("2400", "JPY")  # editing stores it positive
    assert "3 expenses · ¥54,000" in cli()[1]


def test_blank_custom_category(api, cli, alex, pretty):
    api.trip.transactions[0].category_custom = " "
    assert cli()[0] == 0 and cli("log")[0] == 0


def test_printed_exports_cannot_control_the_terminal(api, cli, alex, tmp_path):
    api.trip.transactions[0].description = "\x1b[2J\x9bTaxi"
    for args in (("export", "-"), ("log", "--json"), ("log",)):
        out = cli(*args)[1]
        assert "Taxi" in out and "\x1b" not in out and "\x9b" not in out
    assert json.loads(cli("log", "--json")[1])[2]["description"] == "\x1b[2J\x9bTaxi"


def test_no_tracebacks(api, cli, alex, monkeypatch):
    for amount in ("1e30", "9" * 40):
        assert "too large" in cli("add", amount, "Dinner")[2]

    def surprise(token):
        raise KeyError("Response")

    monkeypatch.setattr(api, "get_tricount", surprise)
    code, _, err = cli()
    assert code == 1 and "Something unexpected" in err


@pytest.mark.parametrize("content", ["", "[]", "{}"])
def test_damaged_credentials(monkeypatch, tmp_path, content):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = tmp_path / "tricount" / "credentials.json"
    path.parent.mkdir()
    path.write_text(content)
    with pytest.raises(CliError, match="Can't read .*credentials.json"):
        connect()
    assert path.read_text() == content


def test_every_request_has_a_timeout(monkeypatch, tmp_path):
    server, timeouts = FakeServer(), []

    def send(session, request, **kwargs):
        timeouts.append(kwargs["timeout"])
        return server.send(session, request)

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(requests.Session, "send", send)
    connect().list_tricounts()  # logs in
    server.valid = "expired"
    connect().list_tricounts()  # is refused, logs in, tries again
    assert len(timeouts) == 5 and set(timeouts) == {30}


@pytest.mark.parametrize("method, warns", [("POST", True), ("GET", False)])
def test_an_unanswered_change_may_have_worked(api, cli, alex, monkeypatch, method, warns):
    request = requests.Request(method, "https://api/registry-entry").prepare()

    for error in (requests.ReadTimeout(request=request), http_error(504, method)):

        def fail(*args, error=error, **kwargs):
            raise error

        monkeypatch.setattr(api, "create_transaction_custom_split", fail)
        assert ("may have worked" in cli("add", "20", "Lunch")[2]) is warns
