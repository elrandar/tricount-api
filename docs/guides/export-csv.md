---
description: >-
  Export a Tricount to CSV or Excel with Python: every expense with its date,
  payer, amount, category and how it was split between members.
---

# Export a tricount to CSV or Excel

This script writes every expense of a tricount to `tricount.csv`, with one column per
member showing their share. The file opens directly in Excel, Google Sheets, Numbers
or LibreOffice.

```python title="export_csv.py"
import csv

from tricount import TransactionStatus, load_client

client = load_client()
tricount = client.get_tricount("tABC123xyz")  # token from the sharing link
names = {m.uuid: m.display_name for m in tricount.members}

with open("tricount.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.writer(f)
    writer.writerow(
        ["date", "description", "type", "paid_by", "amount", "currency", "category"]
        + [m.display_name for m in tricount.members]
    )
    for tx in tricount.transactions:
        if tx.status != TransactionStatus.ACTIVE:
            continue
        shares = {a.membership_uuid: a.amount.as_abs for a in tx.allocations}
        writer.writerow(
            [
                tx.date,
                tx.description,
                tx.transaction_type.value,
                names.get(tx.membership_uuid_owner, ""),
                tx.amount.as_abs,
                tx.amount.currency,
                tx.category_custom or tx.category or "",
            ]
            + [shares.get(m.uuid, 0) for m in tricount.members]
        )
```

```bash
pip install tricount-api
python export_csv.py
```

Example output:

| date | description | type | paid_by | amount | currency | category | Alice | Bob |
|------|-------------|------|---------|--------|----------|----------|-------|-----|
| 2026-12-14 19:15:15 | Dinner | NORMAL | Alice | 30.0 | EUR | FOOD_AND_DRINK | 15.0 | 15.0 |

## Notes

- **Type** is `NORMAL` for an expense, `INCOME` for money received and `BALANCE`
  for a reimbursement between members. See
  [Transaction types](../reference/python.md#transaction-types).
- **Amounts** are in full currency units (`30.0` means 30 EUR), always positive in
  this export.
- **Foreign currencies:** `currency` is the currency the expense was entered in.
- **Excel and accents:** the `utf-8-sig` encoding makes Excel read names like
  "Zoé" or "Müller" correctly.
- **Real `.xlsx` file:** load the CSV with pandas and save it with
  `pandas.read_csv("tricount.csv").to_excel("tricount.xlsx", index=False)`
  (needs `pip install pandas openpyxl`).

## Export all your tricounts

`list_tricounts()` returns every tricount synced to your account (the ones you
created or [joined](manage.md#join-a-tricount)):

```python
for tricount in client.list_tricounts():
    print(tricount.title, tricount.public_identifier_token)
```

Loop over them and reuse the export code above for each one.
