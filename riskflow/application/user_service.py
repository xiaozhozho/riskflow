"""Administrative user lifecycle service."""

from __future__ import annotations

import os
import secrets
from typing import Any

from riskflow.adapters.persistence.audit_store import AuditStore
from riskflow.adapters.persistence.identity_store import IdentityStore
from riskflow.security.passwords import hash_password, validate_new_password


class UserConflict(RuntimeError):
    """Raised when a user operation violates an administrative invariant."""


class UserService:
    """Create and manage local application users."""

    def __init__(self, identity: IdentityStore, audit: AuditStore) -> None:
        self.identity = identity
        self.audit = audit

    def ensure_admin(self) -> dict[str, Any] | None:
        """Create the bootstrap administrator when none exists."""
        if self.identity.count_active_admins():
            return None
        username = os.getenv("RISKFLOW_ADMIN_USERNAME", "admin").strip()
        password = os.getenv("RISKFLOW_ADMIN_PASSWORD")
        if not password:
            password = secrets.token_urlsafe(15)
            target = self.identity.path.parent / "bootstrap_admin.txt"
            target.write_text(f"{username}\n{password}\n", encoding="utf-8")
            target.chmod(0o600)
        return self.identity.create_user(
            username=username,
            display_name="系统管理员",
            password_hash=hash_password(password),
            role="admin",
            can_review=True,
            can_view_sensitive=True,
            must_change_password=True,
        )

    def list_users(self) -> list[dict[str, Any]]:
        return self.identity.list_users()

    def create_user(
        self,
        *,
        actor: dict[str, Any],
        username: str,
        display_name: str,
        role: str,
        can_review: bool = False,
        can_view_sensitive: bool = False,
        temporary_password: str,
        ip_address: str = "",
    ) -> dict[str, Any]:
        username = username.strip()
        display_name = display_name.strip()
        if not username or not display_name:
            raise ValueError("username and display_name are required")
        validate_new_password(username, temporary_password)
        user = self.identity.create_user(
            username=username,
            display_name=display_name,
            password_hash=hash_password(temporary_password),
            role=role,
            can_review=can_review,
            can_view_sensitive=can_view_sensitive,
            must_change_password=True,
        )
        user.pop("password_hash", None)
        self.audit.record(
            actor_user_id=actor["id"],
            action="user.create",
            entity_type="user",
            entity_id=user["id"],
            details={"username": username, "role": role},
            ip_address=ip_address,
        )
        return user

    def update_user(
        self,
        *,
        actor: dict[str, Any],
        user_id: str,
        display_name: str | None = None,
        role: str | None = None,
        status: str | None = None,
        can_review: bool | None = None,
        can_view_sensitive: bool | None = None,
        ip_address: str = "",
    ) -> dict[str, Any]:
        target = self.identity.get_user_by_id(user_id)
        if target["deleted_at"]:
            raise UserConflict("Deleted users cannot be modified")
        disabling = status == "disabled"
        demoting = role == "business" and target["role"] == "admin"
        if actor["id"] == user_id and (disabling or demoting):
            raise UserConflict("Administrators cannot disable or demote themselves")
        losing_admin = (
            target["role"] == "admin" and target["status"] == "active" and (disabling or demoting)
        )
        if losing_admin and not self.identity.count_active_admins_excluding(user_id):
            raise UserConflict("At least one active administrator is required")
        updated = self.identity.update_user(
            user_id,
            display_name=display_name,
            role=role,
            status=status,
            can_review=can_review,
            can_view_sensitive=can_view_sensitive,
        )
        if disabling:
            self.identity.revoke_user_sessions(user_id)
        self.audit.record(
            actor_user_id=actor["id"],
            action="user.update",
            entity_type="user",
            entity_id=user_id,
            details={
                "role": role,
                "status": status,
                "display_name": display_name,
                "can_review": can_review,
                "can_view_sensitive": can_view_sensitive,
            },
            ip_address=ip_address,
        )
        return updated

    def reset_password(
        self,
        *,
        actor: dict[str, Any],
        user_id: str,
        new_password: str,
        ip_address: str = "",
    ) -> dict[str, Any]:
        target = self.identity.get_user_by_id(user_id)
        if target["deleted_at"]:
            raise UserConflict("Deleted users cannot be modified")
        validate_new_password(target["username"], new_password)
        updated = self.identity.update_password(
            user_id,
            hash_password(new_password),
            must_change_password=True,
        )
        self.identity.revoke_user_sessions(user_id)
        self.audit.record(
            actor_user_id=actor["id"],
            action="user.reset_password",
            entity_type="user",
            entity_id=user_id,
            ip_address=ip_address,
        )
        return updated

    def delete_user(
        self,
        *,
        actor: dict[str, Any],
        user_id: str,
        ip_address: str = "",
    ) -> dict[str, Any]:
        target = self.identity.get_user_by_id(user_id)
        if target["deleted_at"]:
            return target
        if actor["id"] == user_id:
            raise UserConflict("Administrators cannot delete themselves")
        if target["role"] == "admin" and not self.identity.count_active_admins_excluding(user_id):
            raise UserConflict("At least one active administrator is required")
        deleted = self.identity.soft_delete_user(user_id)
        self.identity.revoke_user_sessions(user_id)
        self.audit.record(
            actor_user_id=actor["id"],
            action="user.delete",
            entity_type="user",
            entity_id=user_id,
            ip_address=ip_address,
        )
        return deleted
