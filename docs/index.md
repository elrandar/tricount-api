---
title: Tricount API for Python
description: >-
  tricount-api is an unofficial Python client for the Tricount API. Read your
  tricounts, export them to CSV or Excel, back them up, and add expenses from code.
---

# Tricount API for Python

**tricount-api** is an unofficial Python client for the [Tricount](https://tricount.com)
API, the expense-splitting app by bunq. It talks to the same API as the Android app,
so anything you can do in the app you can do from a script.

```bash
pip install tricount-api
```

```python
from tricount import load_client

client = load_client()                       # creates and saves credentials on first run
tricount = client.get_tricount("tABC123xyz")  # the token from the sharing link

for tx in tricount.transactions:
    print(tx.date[:10], tx.description, tx.amount.as_abs, tx.amount.currency)
```

## What you can do with it

<div class="grid cards" markdown>

- **[Export a tricount to CSV or Excel](guides/export-csv.md)**

    Get every expense, who paid and how it was split, in a spreadsheet.

- **[Back up a tricount](guides/backup.md)**

    Save a complete JSON copy of a tricount, on a schedule if you like.

- **[Add expenses from code](guides/add-expenses.md)**

    Equal, custom and ratio splits, income, reimbursements, foreign currencies
    and receipts.

- **[Manage tricounts and members](guides/manage.md)**

    Create, rename, archive and join tricounts; add and rename members.

</div>

## How it works

There is no public Tricount API. This library was built by studying the official
Android app, and it identifies itself as that app. Tricount accounts are
device-based, so there is no username or password: the client generates a key pair
on first use and registers it, just like a fresh install of the app. See
[Getting started](getting-started.md).

Because the API is unofficial, Tricount can change it at any time. The project runs
a [daily check](https://github.com/elrandar/tricount-api/actions/workflows/api-check.yml)
against the live API, and [Troubleshooting](troubleshooting.md) covers the errors
seen so far.

!!! note "Unofficial"
    This project is not affiliated with, endorsed by or supported by Tricount or bunq.
    Use it in line with Tricount's terms of service, and only on tricounts you are
    part of.
