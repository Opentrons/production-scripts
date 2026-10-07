"""Users file and session cookie helpers.

Users live in JSON (``ABR_USERS``, default ``/etc/abr/users.json``). Only
sha256 hex digests are compared. Raw tokens are never stored.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from dataclasses import dataclass
from pathlib import Path


COOKIE = "abr_session"
_MAX_AGE = 8 * 3600


@dataclass
class User:
    id: str
    name: str
    role: str


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.status = status


def users_path() -> Path:
    return Path(os.environ.get("ABR_USERS", "/etc/abr/users.json"))


def _records(path: Path | None = None) -> list[dict]:
    path = path or users_path()
    if not path.is_file():
        return []
    data = json.loads(path.read_text())
    return list(data.get("users") or [])


def load_users(path: Path | None = None) -> list[User]:
    return [User(id=row["id"], name=row["name"], role=row["role"]) for row in _records(path)]


def user_for_token(raw_token: str, path: Path | None = None) -> User | None:
    if not raw_token:
        return None
    digest = hashlib.sha256(raw_token.encode()).hexdigest()
    for row in _records(path):
        stored = row.get("token_sha256") or ""
        if len(stored) == len(digest) and hmac.compare_digest(stored, digest):
            return User(id=row["id"], name=row["name"], role=row["role"])
    return None


def session_cookie(token: str, *, secure: bool) -> str:
    parts = [f"{COOKIE}={token}", "HttpOnly", "SameSite=Strict", "Path=/", f"Max-Age={_MAX_AGE}"]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def clear_session_cookie(*, secure: bool) -> str:
    parts = [f"{COOKIE}=", "HttpOnly", "SameSite=Strict", "Path=/", "Max-Age=0"]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def token_from_cookie(header: str | None) -> str | None:
    if not header:
        return None
    for bit in header.split(";"):
        name, _, value = bit.strip().partition("=")
        if name == COOKIE and value:
            return value
    return None


def open_session(state_dir, raw_token: str, *, secure: bool) -> tuple[User, str]:
    """Check the users file, store an 8-hour session, return the Set-Cookie value."""
    from abr_orchestrator import store

    user = user_for_token(raw_token)
    if user is None:
        raise AuthError("invalid token")
    token = store.create_session_token(state_dir, user)
    return user, session_cookie(token, secure=secure)


def user_for_cookie(state_dir, cookie_header: str | None) -> User | None:
    from abr_orchestrator import store

    token = token_from_cookie(cookie_header)
    if not token:
        return None
    return store.user_for_session(state_dir, token)
