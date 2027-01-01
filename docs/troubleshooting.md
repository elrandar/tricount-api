---
description: >-
  Fix common tricount-api errors: HTTP 422 "Please update your app",
  "Invalid client request", HTTP 400 "UUID is already in use", HTTP 429 rate
  limits and 404 not found.
---

# Troubleshooting

## HTTP 400 "Cannot register device. The provided UUID is already in use."

Since December 19, 2026, Tricount registers each set of credentials only once, and
later logins need the device token returned by that first login. tricount-api
0.1.6 and later save it in the credentials file. Upgrade:

```bash
pip install --upgrade tricount-api
```

Credentials created with an older version never saved their device token and
cannot log in again: `authenticate()` raises `CredentialsNotReusableError`. Delete
or move the old credentials file, let `load_client()` create a new one, and join
your tricounts again with `join_tricount()` and their sharing tokens. You don't
need `link_to_member()` to read or add expenses, and before 0.2.0 it can
[rename a member](guides/manage.md#link-yourself-to-a-member).

## Your changes show up under someone else's name

Tricount links every new account to the first member. Before 0.2.1, the command
line didn't correct that. Upgrade, then join again with your name:

```bash
tricount join https://tricount.com/tABC123xyz --as alex
```

In Python, call [`link_to_member()`](guides/manage.md#link-yourself-to-a-member).

## HTTP 422 "Please update your app"

The client identifies itself as the official Android app, and Tricount rejects old
app versions after some updates. Upgrade first:

```bash
pip install --upgrade tricount-api
```

If no fixed release is out yet, pass the User-Agent of a current app version:

```python
client = load_client(
    user_agent="com.bunq.tricount.android:RELEASE:<version>:<build>:ANDROID:13:C"
)
```

or set the `TRICOUNT_USER_AGENT` environment variable. An explicit `user_agent`
argument takes precedence over the environment variable.

## HTTP 422 "Invalid client request"

The User-Agent must start with `com.bunq.tricount.android`. The Play Store package
name, `com.tribab.tricount.android`, is rejected with this error.

## HTTP 429 Too Many Requests

Tricount rate-limits clients that send many requests in a short time, and the
limit can last ten minutes or more. Wait, then send fewer requests: fetch a
tricount once and work on the returned object rather than fetching it in a loop.

## HTTP 404 or "No tricount found"

Check the token: it is the part of the sharing link that starts with `t`. Tokens
are case-sensitive. `get_tricount_by_id()` only finds tricounts you have created or
joined.

## Is the API down?

A [daily check](https://github.com/elrandar/tricount-api/actions/workflows/api-check.yml)
logs in and reads a test tricount every morning. If it is red, the problem is on
Tricount's side or needs a library update; see the
[open issues](https://github.com/elrandar/tricount-api/issues).
