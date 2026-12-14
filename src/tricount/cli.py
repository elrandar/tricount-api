"""Command-line interface for reading and exporting tricounts."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import requests

from tricount import __version__
from tricount.client import (
    Credentials,
    TransactionStatus,
    TransactionType,
    Tricount,
    TricountAPI,
    load_client,
)


def _default_credentials_path() -> Path:
    config_home = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config_home) / "tricount" / "credentials.json"


def _connect(path: Path) -> TricountAPI:
    """Log in, creating credentials readable only by the current user if needed."""
    if not path.exists():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        Credentials.generate().save(path)
    return load_client(path)


def _token(value: str) -> str:
    """Accept a sharing link or a bare token."""
    token = value.split("?")[0].split("#")[0].rstrip("/").rsplit("/", 1)[-1]
    if not token:
        raise argparse.ArgumentTypeError("expected a sharing link or token")
    return token


def _clean(text: str) -> str:
    """Drop control characters: names and titles are written by other people."""
    return "".join(c if c.isprintable() else " " for c in text)


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _print_balances(balances: dict[str, float], currency: str) -> None:
    width = max((len(_clean(name)) for name in balances), default=0)
    for name, value in balances.items():
        # "+ 0.0" turns -0.0 into 0.0
        print(f"  {_clean(name):<{width}}  {round(value, 2) + 0.0:>12,.2f} {currency}")


def _print_transactions(tricount: Tricount) -> None:
    for tx in sorted(tricount.transactions, key=lambda t: t.date):
        if tx.status != TransactionStatus.ACTIVE:
            continue
        member = tricount.get_member_by_uuid(tx.membership_uuid_owner)
        name = _clean(member.display_name) if member else "?"
        verb = "received by" if tx.transaction_type == TransactionType.INCOME else "paid by"
        amount = f"{tx.amount.as_abs:>12,.2f} {tx.amount.currency}"
        print(f"  {tx.date[:10]}  {amount}  {_clean(tx.description)} ({verb} {name})")


def _list(api: TricountAPI, args: argparse.Namespace) -> None:
    tricounts = api.list_tricounts()
    if args.json:
        _print_json([asdict(t) for t in tricounts])
        return
    if not tricounts:
        print("No tricounts yet. Add one with: tricount join TOKEN", file=sys.stderr)
    for t in tricounts:
        archived = " (archived)" if t.is_archived else ""
        print(f"{t.public_identifier_token}  {t.currency}  {_clean(t.title)}{archived}")


def _show(api: TricountAPI, args: argparse.Namespace) -> None:
    tricount = api.get_tricount(args.token)
    if args.json:
        _print_json(asdict(tricount))
        return
    print(f"{_clean(tricount.title)} ({tricount.currency})\n\nTransactions")
    _print_transactions(tricount)
    print("\nBalances (positive = is owed money)")
    _print_balances(api.get_balances(tricount), tricount.currency)


def _balances(api: TricountAPI, args: argparse.Namespace) -> None:
    tricount = api.get_tricount(args.token)
    balances = api.get_balances(tricount)
    if args.json:
        _print_json({name: round(value, 2) + 0.0 for name, value in balances.items()})
    else:
        _print_balances(balances, tricount.currency)


def _download(api: TricountAPI, args: argparse.Namespace) -> None:
    tricount = api.get_tricount(args.token)
    stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in tricount.title)
    path = args.output or Path(f"{stem[:80] or 'tricount'}.json")
    data = json.dumps(asdict(tricount), indent=2, ensure_ascii=False)
    # "x" refuses to replace an existing file
    with open(path, "w" if args.force else "x", encoding="utf-8") as f:
        f.write(data + "\n")
    print(f"Saved {path}")


def _join(api: TricountAPI, args: argparse.Namespace) -> None:
    tricount = api.join_tricount(args.token)
    print(f"Joined {_clean(tricount.title)}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tricount", description="Read and export tricounts (unofficial client)."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--creds",
        type=Path,
        metavar="FILE",
        help=f"credentials file, created if missing (default: {_default_credentials_path()})",
    )
    commands = parser.add_subparsers(title="commands", metavar="COMMAND", required=True)

    token = argparse.ArgumentParser(add_help=False)
    token.add_argument("token", type=_token, metavar="TOKEN", help="sharing link or token")
    as_json = argparse.ArgumentParser(add_help=False)
    as_json.add_argument("--json", action="store_true", help="print JSON")

    for name, run, parents, text in (
        ("show", _show, [token, as_json], "show expenses and balances"),
        ("balances", _balances, [token, as_json], "show who is owed money"),
        ("download", _download, [token], "save a tricount as a JSON file"),
        ("join", _join, [token], "add a tricount to your list"),
        ("list", _list, [as_json], "list the tricounts you have joined"),
    ):
        command = commands.add_parser(name, parents=parents, help=text, description=text)
        command.set_defaults(run=run)
        if name == "download":
            command.add_argument(
                "-o", "--output", type=Path, metavar="FILE", help="default: <title>.json"
            )
            command.add_argument(
                "-f", "--force", action="store_true", help="replace an existing file"
            )
    return parser


def _describe(error: Exception) -> str:
    if isinstance(error, requests.HTTPError) and error.response is not None:
        try:
            reason = error.response.json()["Error"][0]["error_description"]
        except (ValueError, LookupError, TypeError):
            reason = error.response.reason
        return f"Tricount refused the request (HTTP {error.response.status_code}): {reason}"
    if isinstance(error, FileExistsError):
        return f"{error.filename} already exists (use --force to replace it)"
    if isinstance(error, KeyError):
        return f"missing {error} in the credentials file or Tricount's response"
    return str(error)


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        args.run(_connect(args.creds or _default_credentials_path()), args)
        sys.stdout.flush()
    except BrokenPipeError:  # e.g. `tricount list | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    except KeyboardInterrupt:
        return 130
    except (requests.RequestException, OSError, RuntimeError, ValueError, KeyError) as e:
        print(f"tricount: {_clean(_describe(e))}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
