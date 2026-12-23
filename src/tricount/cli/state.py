"""What the CLI remembers: the current tricount, who you are, and what to undo."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import requests

from tricount.cli.errors import CliError
from tricount.client import Credentials, TricountAPI

UNDO_LIMIT = 20
TIMEOUT = 30  # seconds
AUTH_HEADER = "X-Bunq-Client-Authentication"


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "tricount"


def _write_private(path: Path, text: str) -> None:
    """Write a file only the current user can read, replacing it in one step."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(text)
    os.replace(temporary, path)


@contextmanager
def _locked() -> Iterator[None]:
    """Let one command at a time change the state."""
    path = config_dir() / "state.lock"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(os.open(path, os.O_RDWR | os.O_CREAT, 0o600), "r+") as f:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX)  # released when the file closes
            yield


@dataclass
class State:
    current: str | None = None  # sharing token
    me: dict[str, str] = field(default_factory=dict)  # sharing token -> member UUID
    added: list[dict[str, Any]] = field(default_factory=list)  # newest last

    @classmethod
    def load(cls) -> State:
        path = config_dir() / "state.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(current=data["current"], me=dict(data["me"]), added=list(data["added"]))
        except FileNotFoundError:
            return cls()
        except (ValueError, KeyError, TypeError) as e:
            raise CliError(f"Can't read {path}", "Delete it to start fresh.") from e

    @contextmanager
    def change(self) -> Iterator[None]:
        """Apply changes to what is saved now: another command may have saved since."""
        with _locked():
            self.__dict__.update(State.load().__dict__)
            yield
            self.added = self.added[-UNDO_LIMIT:]
            _write_private(config_dir() / "state.json", json.dumps(asdict(self), indent=2))


def connect() -> TricountAPI:
    """
    Log in, or reuse the last session.

    Tricount refuses logins after a handful in a row, so logging in for every
    command would lock people out. Sessions last a week.
    """
    credentials_path = config_dir() / "credentials.json"
    session_path = config_dir() / "session.json"
    if not credentials_path.exists():
        _write_private(credentials_path, json.dumps(Credentials.generate().to_dict(), indent=2))
    try:
        credentials = Credentials.load(credentials_path)
    except (ValueError, LookupError, TypeError, AttributeError) as e:
        raise CliError(
            f"Can't read {credentials_path}",
            "Restore it from a backup, or remove it and join your tricounts again.",
        ) from e
    api = TricountAPI(credentials)
    without_timeout = api.session.request

    def send(*args: Any, **kwargs: Any) -> requests.Response:
        kwargs["timeout"] = kwargs.get("timeout") or TIMEOUT
        return without_timeout(*args, **kwargs)

    setattr(api.session, "request", send)

    def log_in() -> None:
        known = credentials.device_token
        api.authenticate()
        if credentials.device_token != known:
            _write_private(credentials_path, json.dumps(credentials.to_dict(), indent=2))
        session = {
            "app_id": credentials.app_id,
            "user_id": api.user_id,
            "token": api.session.headers[AUTH_HEADER],
        }
        _write_private(session_path, json.dumps(session))

    def request(*args: Any, **kwargs: Any) -> requests.Response:
        response = send(*args, **kwargs)
        ended = response.status_code == 401 or (
            response.status_code == 403 and "Insufficient authentication" in response.text
        )
        if not ended:
            return response
        # The session ended. Nothing was done, so sending it again is safe.
        setattr(api.session, "request", send)
        log_in()
        return send(*args, **kwargs)

    try:
        session = json.loads(session_path.read_text(encoding="utf-8"))
        if session["app_id"] != credentials.app_id:
            raise ValueError("session of another account")
        api.session.headers[AUTH_HEADER] = session["token"]
        api.user_id = int(session["user_id"])
    except (OSError, ValueError, KeyError, TypeError):
        log_in()
    else:
        api._authenticated = True
        setattr(api.session, "request", request)
    return api
