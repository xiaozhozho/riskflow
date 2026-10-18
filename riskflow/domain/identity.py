"""Identity value objects."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class UserRole(str, Enum):
    """Supported application roles."""

    ADMIN = "admin"
    BUSINESS = "business"


class UserStatus(str, Enum):
    """Account lifecycle state."""

    ACTIVE = "active"
    DISABLED = "disabled"


@dataclass(frozen=True)
class User:
    """Authenticated user record."""

    id: str
    username: str
    display_name: str
    role: str
    status: str
    must_change_password: bool
    last_login_at: str | None = None
    created_at: str = ""
    updated_at: str = ""
    deleted_at: str | None = None

    def to_public_dict(self) -> dict[str, Any]:
        """Return fields safe for API responses."""
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "role": self.role,
            "status": self.status,
            "must_change_password": self.must_change_password,
            "last_login_at": self.last_login_at,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
