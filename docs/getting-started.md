---
description: Install tricount-api, create credentials and read your first tricount from Python.
---

# Getting started

## Install

tricount-api needs Python 3.10 or newer.

```bash
pip install tricount-api
```

or, with [uv](https://docs.astral.sh/uv/):

```bash
uv add tricount-api
```

## Create a client

```python
from tricount import load_client

client = load_client()
```

On the first run, `load_client()` generates a key pair, registers it with Tricount
and saves it to `tricount_credentials.json` in the current directory. Later runs
reuse that file, so you keep the same account. Pass a file path to use a different file (its folder must already exist):

```python
client = load_client("my_credentials.json")
```

!!! warning
    The credentials file is the account. Keep it private and out of version control.

To manage credentials yourself:

```python
from pathlib import Path
from tricount import Credentials, TricountAPI

creds = Credentials.generate()
creds.save(Path("my_credentials.json"))

creds = Credentials.load(Path("my_credentials.json"))
client = TricountAPI(creds)
user_id = client.authenticate()
creds.save(Path("my_credentials.json"))  # keeps the device token from the first login
```

The first login returns a device token, which `authenticate()` stores in
`creds.device_token`. Later logins need it, so save the credentials after the
first `authenticate()`. `load_client()` does this for you.

## Find a tricount's token

Every tricount has a sharing link, which you can copy from the app
(**Share** → **Copy link**). The token is the part that starts with `t`, for example
`tABC123xyz` in `https://tricount.com/tABC123xyz`.

## Read a tricount

```python
tricount = client.get_tricount("tABC123xyz")

print(tricount.title, tricount.currency)
for member in tricount.members:
    print("-", member.display_name)

for tx in tricount.transactions:
    payer = tricount.get_member_by_uuid(tx.membership_uuid_owner)
    print(tx.date[:10], tx.description, tx.amount.as_abs, "paid by", payer.display_name)
```

`get_tricount()` reads a tricount without adding it to your account. To change it,
join it first:

```python
tricount = client.join_tricount("tABC123xyz")
```

This is what the app does when you open a sharing link. The tricount then shows up
in `client.list_tricounts()`.

## Next steps

- [Export a tricount to CSV or Excel](guides/export-csv.md)
- [Back up a tricount](guides/backup.md)
- [Add expenses from code](guides/add-expenses.md)
