"""Opaque session tokens and expiry helpers."""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets

SESSION_COOKIE = "riskflow_session"
SESSION_TTL_HOURS = 8


def new_session_token() -> tuple[str, str]:
    """Return a raw token and its SHA256 storage hash."""
    token = secrets.token_urlsafe(32)
    return token, hash_session_token(token)


def hash_session_token(token: str) -> str:
    """Hash a session token before persistence."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_expiry(hours: int = SESSION_TTL_HOURS) -> dt.datetime:
    """Return a UTC expiry timestamp."""
    return dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)
