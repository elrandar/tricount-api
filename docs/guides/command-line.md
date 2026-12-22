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
```

## Add an expense

```bash
tricount add 42.50 Dinner
tricount add 42.50 Dinner --by bob --for alex,bob
tricount add 9 Taxi -c transport --on yesterday
tricount add 12 Coffee --in home                # another tricount, just this once
tricount undo                                   # remove the last one you added
```

You pay and everybody shares equally unless you say otherwise. Names can be
shortened as long as they are unambiguous, and `me` is you.

## Use it in scripts

A command only asks a question when something is missing and a terminal is
attached. Otherwise it stops with an error and exit code 1, so it never hangs.
Give everything up front:

```bash
tricount join https://tricount.com/tABC123xyz --as alex
tricount use tokyo --as alex
tricount add 42.50 Dinner --in tokyo --by alex
```

Results go to standard output, errors and progress to standard error. Colours are
off when the output isn't a terminal, or when `NO_COLOR` is set.

## Files

The command keeps its files in `~/.config/tricount/` (or `$XDG_CONFIG_HOME/tricount/`),
readable only by you. Who you are is remembered there and not sent to Tricount.
`credentials.json` is your account: keep it private.
