"""Errors shown to the user as one line, with an optional hint."""

from __future__ import annotations


class CliError(Exception):
    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint
