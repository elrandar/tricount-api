"""Check that the Tricount API still works with this client.

Logs in with saved test credentials and reads a test tricount, without
creating anything. Expects these environment variables:

  TRICOUNT_CREDENTIALS  contents of a credentials JSON file
  TRICOUNT_TEST_TOKEN   sharing token of the test tricount, which must hold
                        one 30.00 EUR expense paid by Alice, split with Bob
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from typing import Any

import requests

from tricount import Credentials, TricountAPI


def describe(error: Exception) -> str:
    if isinstance(error, requests.HTTPError) and error.response is not None:
        try:
            reason = error.response.json()["Error"][0]["error_description"]
        except (ValueError, LookupError, TypeError):
            reason = error.response.reason
        return f"HTTP {error.response.status_code}: {reason}"
    return f"{type(error).__name__}: {error}"


def step(name: str, run: Callable[[], Any]) -> Any:
    try:
        result = run()
    except Exception as e:
        print(f"FAIL  {name}\n      {describe(e)}")
        sys.exit(1)
    print(f"ok    {name}")
    return result


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> None:
    def load() -> tuple[Credentials, str]:
        # Error messages name what is wrong but never include the values.
        for name in ("TRICOUNT_CREDENTIALS", "TRICOUNT_TEST_TOKEN"):
            check(bool(os.environ.get(name)), f"secret {name} is not set")
        try:
            data = json.loads(os.environ["TRICOUNT_CREDENTIALS"])
            creds = Credentials(app_id=data["app_id"], public_key_pem=data["public_key_pem"])
        except (ValueError, KeyError, TypeError):
            raise ValueError(
                "TRICOUNT_CREDENTIALS must be the contents of a credentials JSON file"
            ) from None
        return creds, os.environ["TRICOUNT_TEST_TOKEN"].strip()

    creds, token = step("load secrets", load)
    api = TricountAPI(creds)

    step("log in", api.authenticate)

    def listed() -> None:
        tokens = [t.public_identifier_token for t in api.list_tricounts()]
        check(token in tokens, "test tricount missing from list_tricounts()")

    step("list tricounts", listed)
    tricount = step("read test tricount", lambda: api.get_tricount(token))

    def contents() -> None:
        names = {m.display_name for m in tricount.members}
        check({"Alice", "Bob"} <= names, f"unexpected members: {sorted(names)}")
        amounts = [tx.amount.as_float for tx in tricount.transactions]
        check(amounts == [-30.0], f"unexpected transactions: {amounts}")
        check(bool(tricount.transactions[0].date), "transaction has no date")

    step("parse members and transactions", contents)

    def balances() -> None:
        result = api.get_balances(tricount)
        check(
            result.get("Alice") == 15.0 and result.get("Bob") == -15.0,
            f"unexpected balances: {result}",
        )

    step("compute balances", balances)


if __name__ == "__main__":
    main()
