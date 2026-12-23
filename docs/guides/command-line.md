---
description: >-
  Use Tricount from the terminal: see balances, add expenses and undo them with
  the tricount command, interactively or in scripts.
---

# Use the command line

```bash
uv tool install "tricount-api[cli]"
```

## Start

```bash
tricount join https://tricount.com/tABC123xyz   # asks which member you are
tricount                                        # balances and latest expenses
tricount use                                    # switch to another tricount
tricount list                                   # all your tricounts
tricount new Ski trip -c EUR --as Alex --with Bob,Chloé
```

## Add an expense

```bash
tricount add 42.50 Dinner
tricount add 42.50 Dinner --by bob --for alex,bob
tricount add 90 Hotel --split alex:2,bob:1
tricount add 9 Taxi -c transport --on yesterday
tricount add 12 Coffee --in home                # another tricount, just this once
tricount undo                                   # remove the last one you added
```

You pay and everybody shares equally unless you say otherwise. Names can be
shortened as long as they are unambiguous, and `me` is you. If two tricounts have
the same name, use the code at the end of their sharing link instead.

## Look back and settle up

```bash
tricount log --by bob --since monday
tricount settle                                 # who should pay whom; changes nothing
tricount pay bob 14.40                          # record that you paid Bob back
tricount export trip.csv                        # or trip.json
```

## Manage members

```bash
tricount member add Dan Eve
tricount member rename dan Daniel
tricount member remove eve
tricount leave ski                              # only takes it off your list
```

These member changes are seen by everybody. Tricount only removes members who
aren't part of any expense or payment.

## Use it in scripts

A command only asks a question when something is missing and a terminal is
attached. Otherwise it stops with an error and a non-zero exit code, so it never
hangs. Give everything up front:

```bash
tricount join https://tricount.com/tABC123xyz --as alex
tricount add 42.50 Dinner --in tokyo --by alex
tricount member remove eve --yes
```

`tricount`, `log`, `settle` and `list` print tab-separated values when the output
isn't a terminal, and JSON with `--json`:

```bash
tricount log | cut -f 4,5
tricount settle --json | jq '.[] | select(.from == "Alex")'
```

In JSON, `balances` and `shares` are lists with each member's ID, name and amount.

An option with an empty value, like `--for "$WHO"` when the variable isn't set, is
an error, so a mistake in a script never charges everybody.

If Tricount doesn't answer within 30 seconds the command stops. When it had already
sent a change, it says so: check `tricount log` before running it again.

Results go to standard output, errors and progress to standard error. `NO_COLOR`
turns colours off.

## Files

The command keeps its files in `~/.config/tricount/` (or `$XDG_CONFIG_HOME/tricount/`),
readable only by you. Who you are is remembered there and not sent to Tricount.
`credentials.json` is your account: keep it private.
