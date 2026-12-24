"""Application-level errors returned as a predictable JSON envelope."""

from __future__ import annotations


class AppError(Exception):
    """An expected error with a user-facing (Chinese) message."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
