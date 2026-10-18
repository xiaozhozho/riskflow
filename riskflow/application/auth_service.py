"""Authentication application service."""

from __future__ import annotations

from typing import Any

from riskflow.adapters.persistence.identity_store import IdentityStore
from riskflow.security.passwords import (
    hash_password,
    validate_new_password,
    verify_password,
)
from riskflow.security.sessions import (
    hash_session_token,
    new_session_token,
    session_expiry,
)


class AuthService:
    """Authenticate users and manage server-side sessions."""

    def __init__(self, identity: IdentityStore) -> None:
        self.identity = identity

    def login(
        self,
        username: str,
        password: str,
        user_agent: str = "",
        ip_address: str = "",
    ) -> dict[str, Any]:
        record = self.identity.get_user_by_username(username)
        if (
            record is None
            or record["deleted_at"] is not None
            or record["status"] != "active"
            or not verify_password(password, record["password_hash"])
        ):
            raise ValueError("用户名或密码错误")
        token, token_hash = new_session_token()
        expires_at = session_expiry().isoformat(timespec="seconds")
        self.identity.create_session(
            user_id=record["id"],
            token_hash=token_hash,
            expires_at=expires_at,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        self.identity.update_last_login(record["id"])
        user = {key: value for key, value in record.items() if key not in {"password_hash"}}
        return {"user": user, "token": token, "expires_at": expires_at}

    def resolve(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        return self.identity.resolve_session(hash_session_token(token))

    def logout(self, token: str) -> None:
        if token:
            self.identity.revoke_session(hash_session_token(token))

    def change_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str,
        *,
        current_token: str | None = None,
    ) -> dict[str, Any]:
        record = self.identity.get_user_by_id(user_id, include_secret=True)
        if not verify_password(current_password, record["password_hash"]):
            raise ValueError("Current password is incorrect")
        validate_new_password(record["username"], new_password)
        self.identity.update_password(user_id, hash_password(new_password))
        self.identity.revoke_user_sessions(
            user_id,
            except_token_hash=hash_session_token(current_token) if current_token else None,
        )
        return self.identity.get_user_by_id(user_id)
