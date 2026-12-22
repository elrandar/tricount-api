---
description: >-
  Add expenses to a Tricount from Python: equal, custom and ratio splits, income,
  reimbursements, foreign currencies, categories and receipt attachments.
---

# Add expenses from code

Join the tricount first, then pick its members by name:

```python
from tricount import Category, load_client

client = load_client()
tricount = client.join_tricount("tABC123xyz")

alice = tricount.get_member_by_name("Alice")
bob = tricount.get_member_by_name("Bob")
charlie = tricount.get_member_by_name("Charlie")
```

Amounts are always passed as positive numbers in full currency units: `50` is
50 EUR, `5000` is 5000 JPY. You can add an expense on behalf of any member.

## Split equally

```python
tx_id = client.create_transaction(
    tricount=tricount,
    description="Dinner at restaurant",
    amount=50,
    payer=alice,
    split_among=[alice, bob],
    category=Category.FOOD_AND_DRINK,
)
```

## Split by amounts

```python
tx_id = client.create_transaction_custom_split(
    tricount=tricount,
    description="Hotel room",
    amount=100,
    payer=alice,
    allocations=[
        (alice, 30),
        (bob, 70),
    ],
)
```

## Split by shares

```python
tx_id = client.create_transaction_ratio_split(
    tricount=tricount,
    description="Group activity",
    amount=90,
    payer=alice,
    split_ratios=[
        (alice, 1),    # 1/4 = 22.50
        (bob, 2),      # 2/4 = 45.00
        (charlie, 1),  # 1/4 = 22.50
    ],
)
```

## Income

Money the group receives, such as a refund or a deposit returned:

```python
tx_id = client.create_income(
    tricount=tricount,
    description="Deposit returned",
    amount=30,
    receiver=alice,
    split_among=[alice, bob],
)
```

## Reimbursements

A payment between two members, to settle up:

```python
tx_id = client.create_reimbursement(
    tricount=tricount,
    payer=bob,
    receiver=alice,
    amount=25,
    description="Settling up",
)
```

## Foreign currencies

Enter an expense in another currency. Without `exchange_rate`, the current rate is
fetched for you.

```python
tx_id = client.create_transaction(
    tricount=tricount,  # a JPY tricount
    description="Coffee in NYC",
    amount=15,          # 15 USD
    payer=alice,
    split_among=[alice, bob],
    currency="USD",
)

tx_id = client.create_transaction(
    tricount=tricount,
    description="Souvenir",
    amount=100,
    payer=alice,
    split_among=[alice, bob],
    currency="USD",
    exchange_rate=150,  # 1 USD = 150 JPY
)

rates = client.get_exchange_rates("USD")
print(rates["JPY"])
```

## Categories

| Category | Emoji | Shown in the app as |
|----------|-------|---------------------|
| `TRAVEL` | 🛏 | Accommodation |
| `ENTERTAINMENT` | 🎤 | Entertainment |
| `GROCERIES` | 🛒 | Groceries |
| `HEALTHCARE` | 🦷 | Healthcare |
| `INSURANCE` | 🧯 | Insurance |
| `RENT_AND_UTILITIES` | 🏠 | Rent & Utilities |
| `FOOD_AND_DRINK` | 🍔 | Restaurants |
| `SHOPPING` | 🛍 | Shopping |
| `TRANSPORT` | 🚕 | Transport |
| `OTHER` | ✋ | Other |

Custom categories are a label followed by an emoji. When `category_custom` is set,
the category becomes `OTHER` and the app shows the custom label.

```python
client.create_transaction(
    tricount=tricount,
    description="Morning latte",
    amount=5.50,
    payer=alice,
    split_among=[alice, bob],
    category_custom="Coffee ☕️",
)

print(client.get_custom_categories(tricount))  # ["Coffee ☕️", ...]
```

## Receipts and attachments

```python
from pathlib import Path

attachment_id = client.upload_transaction_attachment(tricount, Path("receipt.jpg"))

tx_id = client.create_transaction(
    tricount=tricount,
    description="Groceries",
    amount=35,
    payer=alice,
    split_among=[alice, bob],
    attachment_ids=[attachment_id],
)

client.add_transaction_attachment(tricount, tx_id, attachment_id)
client.remove_transaction_attachment(tricount, tx_id, attachment_id)
```

Images that are not tied to an expense go in the tricount's gallery:

```python
attachment_uuid = client.upload_gallery_attachment(tricount, Path("photo.jpg"))

for att in client.list_gallery_attachments(tricount):
    print(att.uuid, att.original_url)

client.delete_gallery_attachment(tricount, attachment_uuid)
```

## Edit or delete an expense

```python
client.edit_transaction(
    tricount=tricount,
    transaction_id=123,
    description="Updated description",
    amount=60,
    category=Category.SHOPPING,
)

client.delete_transaction(tricount, transaction_id=123)
```
