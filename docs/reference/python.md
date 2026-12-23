---
description: >-
  Reference for the tricount-api Python client: data classes, amounts,
  transaction types, balances and error handling.
---

# Python client reference

Everything is exported from the `tricount` package:

```python
from tricount import (
    TricountAPI, load_client, Credentials,
    Tricount, Member, Transaction, Allocation, Amount,
    Category, TransactionType, TransactionStatus,
)
```

## Data classes

### Tricount

```python
@dataclass
class Tricount:
    id: int
    uuid: str
    title: str
    description: str
    currency: str
    public_identifier_token: str  # the sharing token
    members: list[Member]
    transactions: list[Transaction]
    emoji: Optional[str]
    category: Optional[str]
    status: str                   # "READ_WRITE", or "READ_ONLY" when archived
    membership_uuid_active: Optional[str]

    def get_member_by_name(self, name: str) -> Optional[Member]: ...
    def get_member_by_uuid(self, uuid: str) -> Optional[Member]: ...
    is_archived: bool
    linked_member: Optional[Member]
```

### Member

```python
@dataclass
class Member:
    id: int
    uuid: str            # also available as membership_uuid
    display_name: str
    status: str          # "ACTIVE", "INACTIVE" or "DELETED"
```

### Transaction

```python
@dataclass
class Transaction:
    id: Optional[int]
    uuid: str
    description: str
    amount: Amount
    membership_uuid_owner: str          # who paid
    allocations: list[Allocation]       # who it was split between
    date: str
    status: TransactionStatus
    transaction_type: TransactionType   # NORMAL, INCOME or BALANCE
    category: Optional[str]
    category_custom: Optional[str]
```

### Allocation

```python
@dataclass
class Allocation:
    membership_uuid: str
    amount: Amount
    allocation_type: AllocationType  # AMOUNT or RATIO
    share_ratio: Optional[int]
```

## Amounts

The API stores amounts as strings in full currency units, not cents: `"1500"` is
1500 JPY and `"15.5"` is 15.50 EUR. Expenses are negative, income and
reimbursements are positive. When creating transactions you always pass positive
amounts and the client sets the sign.

```python
tx = tricount.transactions[0]
tx.amount.value     # "-1500"
tx.amount.as_float  # -1500.0
tx.amount.as_abs    # 1500.0
tx.amount.currency  # "JPY"
```

## Transaction types

| Type | Meaning | Sign |
|------|---------|------|
| `NORMAL` | An expense: someone paid for something | negative |
| `INCOME` | Money received by the group, such as a refund | positive |
| `BALANCE` | A reimbursement between members | positive |

## Balances

```python
for name, balance in client.get_balances(tricount).items():
    if balance > 0:
        print(f"{name} is owed {balance:.2f} {tricount.currency}")
    elif balance < 0:
        print(f"{name} owes {-balance:.2f} {tricount.currency}")
    else:
        print(f"{name} is settled up")
```

## Errors

API errors raise `requests.HTTPError`:

```python
import requests

try:
    tricount = client.get_tricount("tWrongToken")
except requests.HTTPError as e:
    if e.response.status_code == 404:
        print("Tricount not found")
    else:
        print("API error:", e)
```

See [Troubleshooting](../troubleshooting.md) for the errors you are most likely
to see.

## Known limitations

- A tricount's `description` and `currency` can only be set at creation.
- Members who are part of a transaction can't be deleted: the API answers 200 but keeps them.
- `create_settlement()` raises `NotImplementedError`: the API endpoint returns 404. Use
  `get_balances()` to see who owes what.
- `update_tricount_description()` raises `NotImplementedError`: the API ignores the change.
  Set the description in `create_tricount()`.
