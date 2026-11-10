"""Accounts: password hashing, sign-up rules and login lockout.

Users live in the ``users`` table of ``orchestrator.db`` (see ``store``). Passwords are
stored as scrypt hashes with a per-user salt; raw passwords are never stored.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time
from dataclasses import dataclass, field


COOKIE = "abr_session"
_USERNAME = re.compile(r"^[a-z0-9._-]{3,32}$")
_MIN_PASSWORD = 8
_N, _R, _P = 2**14, 8, 1
_LOCK_AFTER, _LOCK_S = 5, 60
# ponytail: in-memory and per process; move to the database if the API ever runs more than one worker.
_failures: dict[str, list[float]] = {}


@dataclass
class User:
    id: str
    name: str
    role: str
    prefs: dict = field(default_factory=dict)


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def default_role() -> str:
    role = os.environ.get("ABR_DEFAULT_ROLE", "operator")
    return role if role in ("manager", "developer", "operator", "admin") else "operator"


def check_new(username: str, password: str) -> None:
    if not _USERNAME.match(username):
        raise AuthError("username must be 3-32 letters, digits, '.', '_' or '-'")
    if len(password) < _MIN_PASSWORD:
        raise AuthError(f"password must be at least {_MIN_PASSWORD} characters")


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${_scrypt(password, salt).hex()}"


_DUMMY = hash_password(secrets.token_hex(8))


def verify_password(password: str, stored: str | None) -> bool:
    """A missing user still pays for one scrypt, so timing does not reveal which usernames exist."""
    try:
        _, n, r, p, salt, digest = (stored or _DUMMY).split("$")
        found = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p))
    except ValueError:
        return False
    return stored is not None and hmac.compare_digest(found.hex(), digest)


def check_lock(key: str) -> None:
    recent = [at for at in _failures.get(key, []) if time.monotonic() - at < _LOCK_S]
    _failures[key] = recent
    if len(recent) >= _LOCK_AFTER:
        raise AuthError("too many attempts, try again in a minute", 429)


def record_failure(key: str) -> None:
    _failures.setdefault(key, []).append(time.monotonic())


def clear_failures(key: str) -> None:
    _failures.pop(key, None)
