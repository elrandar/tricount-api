---
description: >-
  Back up a Tricount to a JSON file with Python, and keep daily backups with cron
  or a scheduled GitHub Action.
---

# Back up a tricount

A backup keeps a complete copy of a tricount, including members, expenses,
allocations and categories, in a JSON file you control.

```python title="backup.py"
import dataclasses
import json
from datetime import date

from tricount import load_client

client = load_client()
tricount = client.get_tricount("tABC123xyz")

path = f"tricount-{tricount.public_identifier_token}-{date.today()}.json"
with open(path, "w", encoding="utf-8") as f:
    json.dump(dataclasses.asdict(tricount), f, ensure_ascii=False, indent=2)
print(f"Saved {len(tricount.transactions)} transactions to {path}")
```

```console
$ python backup.py
Saved 128 transactions to tricount-tABC123xyz-2026-12-15.json
```

## Back up every tricount

```python
for tricount in client.list_tricounts():
    full = client.get_tricount(tricount.public_identifier_token)
    ...  # same as above
```

## Run it every day

With cron on Linux or macOS (`crontab -e`):

```cron
0 3 * * * cd /path/to/backups && /path/to/venv/bin/python backup.py
```

Keep the credentials file next to the script, or pass its path to
`load_client()`.

!!! tip "Restoring"
    There is no one-click restore. The backup has everything needed to recreate
    expenses with the functions in [Add expenses from code](add-expenses.md).
