import json
import stat
import sys

import pytest
import requests

from tricount import cli
from tricount.client import Allocation, Amount, Member, Transaction, Tricount, TricountAPI


def make_tricount(title="Trip"):
    return Tricount(
        id=1,
        uuid="t",
        title=title,
        description="",
        currency="EUR",
        public_identifier_token="tABC",
        members=[Member(1, "a", "Alice"), Member(2, "b", "Bob")],
        transactions=[
            Transaction(
                id=1,
                uuid="x",
                description="Dinner [/oops]",
                amount=Amount("-30.00", "EUR"),
                membership_uuid_owner="a",
                allocations=[
                    Allocation(membership_uuid="a", amount=Amount("-15.00", "EUR")),
                    Allocation(membership_uuid="b", amount=Amount("-15.00", "EUR")),
                ],
                date="2026-12-14 10:00:00",
            )
        ],
    )


class FakeAPI:
    get_balances = TricountAPI.get_balances

    def __init__(self, tricount):
        self.tricount = tricount
        self.tokens = []

    def get_tricount(self, token):
        self.tokens.append(token)
        return self.tricount

    join_tricount = get_tricount

    def list_tricounts(self):
        return [self.tricount]


@pytest.fixture
def api(monkeypatch, tmp_path):
    fake = FakeAPI(make_tricount())
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(cli, "load_client", lambda path: fake)
    return fake


def test_show(api, capsys):
    assert cli.main(["show", "tABC"]) == 0
    out = capsys.readouterr().out
    assert "30.00 EUR  Dinner [/oops] (paid by Alice)" in out
    assert "-15.00 EUR" in out


def test_json_output_is_valid(api, capsys):
    assert cli.main(["show", "tABC", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "Trip"
    assert cli.main(["balances", "tABC", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"Alice": 15.0, "Bob": -15.0}


def test_list_and_join(api, capsys):
    assert cli.main(["list"]) == 0
    assert cli.main(["join", "tABC"]) == 0
    assert capsys.readouterr().out == "tABC  EUR  Trip\nJoined Trip\n"


@pytest.mark.parametrize(
    "value", ["tABC", "https://tricount.com/tABC", "tricount.com/en/tABC/", "tricount.com/tABC?x=1"]
)
def test_accepts_links_and_tokens(api, value):
    cli.main(["show", value])
    assert api.tokens == ["tABC"]


def test_control_characters_are_removed(api, capsys):
    api.tricount = make_tricount("Trip\x1b[2J\nfake")
    cli.main(["list"])
    out = capsys.readouterr().out
    assert "\x1b" not in out and out.count("\n") == 1


def test_download_does_not_overwrite(api, tmp_path, capsys):
    target = tmp_path / "Trip.json"
    target.write_text("mine")
    assert cli.main(["download", "tABC"]) == 1
    assert target.read_text() == "mine"
    assert "--force" in capsys.readouterr().err
    assert cli.main(["download", "tABC", "--force"]) == 0
    assert json.loads(target.read_text())["title"] == "Trip"


def test_download_name_stays_in_current_folder(api, tmp_path):
    api.tricount = make_tricount("../../evil")
    assert cli.main(["download", "tABC"]) == 0
    assert (tmp_path / "______evil.json").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_credentials_are_private(api, tmp_path):
    cli.main(["list"])
    path = tmp_path / "config" / "tricount" / "credentials.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text())["app_id"]


def test_server_errors_are_readable(api, monkeypatch, capsys):
    response = requests.Response()
    response.status_code = 422
    response._content = b'{"Error":[{"error_description":"Invalid client request."}]}'

    def fail(path):
        raise requests.HTTPError(response=response)

    monkeypatch.setattr(cli, "load_client", fail)
    assert cli.main(["list"]) == 1
    assert "HTTP 422): Invalid client request." in capsys.readouterr().err
