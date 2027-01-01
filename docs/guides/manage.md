---
description: >-
  Create, join, rename, archive and delete tricounts, and add, rename or remove
  members, with the tricount-api Python client.
---

# Manage tricounts and members

## Join a tricount

```python
tricount = client.join_tricount("tABC123xyz")

# Faster when you don't need the expenses:
tricount = client.join_tricount("tABC123xyz", fetch_full=False)
```

Joining works like opening the sharing link in the app: the tricount is added to
your account and you can edit it. You are linked to the first member.

### Link yourself to a member

The link decides whose balance the app shows as "yours", and whose name others see
on the changes you make. You can add expenses for any member either way, and once
linked you can switch members but not unlink. On the command line,
`tricount join LINK --as NAME` links you.

```python
print(tricount.linked_member.display_name)

client.link_to_member(tricount, bob)
```

!!! warning "Before 0.2.0"

    In older versions, `link_to_member()` renames the member you were linked to
    before to "tricount participant", for everyone in the tricount. Upgrade, or give
    the name back with `rename_member()`.

## Create and list tricounts

```python
tricount_id = client.create_tricount(
    title="Trip to Tokyo",
    currency="JPY",
    description="Summer vacation",
)

for tricount in client.list_tricounts():
    print(tricount.title, tricount.public_identifier_token)

tricount = client.get_tricount_by_id(tricount_id)
```

## Update, archive, leave or delete

```python
client.update_tricount(tricount, title="Tokyo 2026", emoji="🗼")

client.archive_tricount(tricount)
client.unarchive_tricount(tricount)

client.leave_tricount(tricount)   # remove it from your account, keep it for others
client.delete_tricount(tricount)  # delete it for everyone (tricounts you created)
```

A tricount's currency and description can only be set when it is created.

## Members

```python
client.add_members(tricount, ["Alice", "Bob", "Charlie"])

alice = tricount.get_member_by_name("Alice")
client.rename_member(tricount, alice, "Alice Smith")

client.delete_member(tricount, alice)
```

A member who is part of an expense or payment can't be removed: the API answers
without an error, but keeps them in the tricount.

## Fetch several tricounts at once

```python
result = client.sync_tricounts(
    active_tokens=["token1", "token2"],
    archived_tokens=["token3"],
)

for tc in result["active"]:
    print("Active:", tc.title)
for tc in result["archived"]:
    print("Archived:", tc.title)
```
