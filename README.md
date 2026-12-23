# tricount-api: Tricount API client for Python

[![PyPI](https://img.shields.io/pypi/v/tricount-api)](https://pypi.org/project/tricount-api/)
[![Python](https://img.shields.io/pypi/pyversions/tricount-api)](https://pypi.org/project/tricount-api/)
[![API check](https://github.com/elrandar/tricount-api/actions/workflows/api-check.yml/badge.svg)](https://github.com/elrandar/tricount-api/actions/workflows/api-check.yml)
[![Docs](https://img.shields.io/badge/docs-elrandar.github.io-teal)](https://elrandar.github.io/tricount-api/)

Read, export, back up and automate your [Tricount](https://tricount.com) expenses
from Python. **tricount-api** is an unofficial client for the Tricount (bunq) API,
reverse-engineered from the Android app: anything you can do in the app, you can
do from a script.

**Documentation: <https://elrandar.github.io/tricount-api/>**

## What you can do

- [Export a tricount to CSV or Excel](https://elrandar.github.io/tricount-api/guides/export-csv/)
- [Back up a tricount to JSON](https://elrandar.github.io/tricount-api/guides/backup/), on a schedule
- [Add expenses from code](https://elrandar.github.io/tricount-api/guides/add-expenses/):
  equal, custom and ratio splits, income, reimbursements, foreign currencies,
  categories and receipts
- [Manage tricounts and members](https://elrandar.github.io/tricount-api/guides/manage/):
  create, join, archive, add and rename members
- Compute balances, and read the [HTTP API documentation](https://elrandar.github.io/tricount-api/reference/http-api/)
  if you want to call the API from another language

## Installation

```bash
pip install tricount-api
```

Requires Python 3.10 or newer.

## Quick start

```python
from tricount import load_client

# Creates and saves credentials to tricount_credentials.json on first run
client = load_client()

# The token is the part of the sharing link that starts with "t"
tricount = client.get_tricount("tABC123xyz")

print(tricount.title, [m.display_name for m in tricount.members])
for tx in tricount.transactions:
    print(tx.date[:10], tx.description, tx.amount.as_abs, tx.amount.currency)

# To add expenses, join the tricount first (like opening its link in the app)
tricount = client.join_tricount("tABC123xyz")
alice = tricount.get_member_by_name("Alice")
bob = tricount.get_member_by_name("Bob")

client.create_transaction(
    tricount=tricount,
    description="Dinner",
    amount=50,  # full currency units: 50 EUR
    payer=alice,
    split_among=[alice, bob],
)
```

See the [getting started guide](https://elrandar.github.io/tricount-api/getting-started/)
for credentials and more examples.

## Command line

```bash
uv tool install "tricount-api[cli]"

tricount join https://tricount.com/tABC123xyz
tricount add 42.50 Dinner
tricount
```

See the [command line guide](https://elrandar.github.io/tricount-api/guides/command-line/).

## "Please update your app" (HTTP 422)

The client identifies itself as the official Android app, and Tricount rejects
outdated app versions after some updates. Upgrade with
`pip install --upgrade tricount-api`. If no fixed release is out yet, supply a
current User-Agent yourself:

```python
client = load_client(user_agent="com.bunq.tricount.android:RELEASE:<version>:<build>:ANDROID:13:C")
```

or set the `TRICOUNT_USER_AGENT` environment variable. An explicit `user_agent`
argument takes precedence over the environment variable.

Keep the `com.bunq.tricount.android` prefix: the Play Store package name
(`com.tribab.tricount.android`) is rejected with "Invalid client request".
More in [Troubleshooting](https://elrandar.github.io/tricount-api/troubleshooting/).

## Documentation

- [Getting started](https://elrandar.github.io/tricount-api/getting-started/)
- [Python client reference](https://elrandar.github.io/tricount-api/reference/python/)
- [HTTP API reference](https://elrandar.github.io/tricount-api/reference/http-api/)
  (also in [API.md](API.md))

To preview the docs locally: `uv run --group docs mkdocs serve`.

## License

MIT. This is an unofficial client created through reverse engineering. It is not
affiliated with or endorsed by Tricount or bunq. Use it responsibly and in
accordance with Tricount's terms of service.
