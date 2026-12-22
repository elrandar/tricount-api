"""The ``tricount`` command. Needs the optional dependencies: tricount-api[cli]."""

from __future__ import annotations

import sys


def main() -> None:
    try:
        from tricount.cli.app import run
    except ModuleNotFoundError as e:
        if (e.name or "").split(".")[0] not in {"typer", "rich", "questionary"}:
            raise
        sys.exit(
            "The tricount command needs a few extra packages. Install them with:\n\n"
            '  uv tool install "tricount-api[cli]"\n'
            '  pip install "tricount-api[cli]"'
        )
    run()
