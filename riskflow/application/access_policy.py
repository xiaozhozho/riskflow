"""Single authorization policy for user-owned and shared resources."""

from __future__ import annotations

import re
from typing import Any


def can_view(user: dict[str, Any], resource: dict[str, Any]) -> bool:
    """Whether a user may read a resource."""
    if user.get("role") == "admin":
        return True
    if resource.get("deleted_at"):
        return False
    return resource.get("owner_user_id") == user.get("id") or resource.get("visibility") == "shared"


def can_edit(user: dict[str, Any], resource: dict[str, Any]) -> bool:
    """Whether a user may mutate or re-share a resource."""
    if resource.get("deleted_at"):
        return False
    return user.get("role") == "admin" or resource.get("owner_user_id") == user.get("id")


def visibility_where(
    user: dict[str, Any],
    *,
    alias: str = "",
) -> tuple[str, list[Any]]:
    """Return a SQL predicate and parameters for list/detail visibility."""
    prefix = f"{alias}." if alias else ""
    if alias and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", alias):
        raise ValueError("Unsafe SQL alias")
    if user.get("role") == "admin":
        return "1 = 1", []
    predicate = (
        f"({prefix}deleted_at IS NULL AND ("
        f"{prefix}owner_user_id = ? OR {prefix}visibility = 'shared'))"
    )
    return predicate, [user["id"]]
