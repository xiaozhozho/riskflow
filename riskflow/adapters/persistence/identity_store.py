"""SQLite persistence for users and server-side sessions."""

from __future__ import annotations

import datetime as dt
import sqlite3
import uuid
from pathlib import Path
from typing import Any


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _public_user(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    record = dict(row)
    return {
        "id": record["id"],
        "username": record["username"],
        "display_name": record["display_name"],
        "role": record["role"],
        "status": record["status"],
        "can_review": bool(record.get("can_review", 0)),
        "can_view_sensitive": bool(record.get("can_view_sensitive", 0)),
        "must_change_password": bool(record["must_change_password"]),
        "last_login_at": record.get("last_login_at"),
        "created_at": record["created_at"],
        "updated_at": record["updated_at"],
    }


class IdentityStore:
    """User/session repository backed by the application SQLite database."""

    def __init__(self, path: str | Path) -> None:
        from riskflow.adapters.persistence.migrations import apply_migrations

        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        apply_migrations(self.path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def create_user(
        self,
        *,
        username: str,
        display_name: str,
        password_hash: str,
        role: str,
        can_review: bool = False,
        can_view_sensitive: bool = False,
        must_change_password: bool = True,
        status: str = "active",
        user_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a user and return its public representation."""
        if role not in {"admin", "business"}:
            raise ValueError("role must be admin or business")
        if status not in {"active", "disabled"}:
            raise ValueError("status must be active or disabled")
        identifier = user_id or _new_id("user")
        now = _now()
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO users
                        (id, username, display_name, password_hash, role, status,
                         can_review, can_view_sensitive, must_change_password,
                         created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        identifier,
                        username.strip(),
                        display_name.strip(),
                        password_hash,
                        role,
                        status,
                        int(can_review),
                        int(can_view_sensitive),
                        int(must_change_password),
                        now,
                        now,
                    ),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("Username already exists") from error
        return self.get_user_by_id(identifier, include_secret=True)

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
                (username.strip(),),
            ).fetchone()
        if row is None:
            return None
        result = _public_user(row)
        result["password_hash"] = row["password_hash"]
        result["deleted_at"] = row["deleted_at"]
        result["team_ids"] = self.team_ids_for_user(result["id"])
        return result

    def get_user_by_id(self, user_id: str, *, include_secret: bool = False) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown user: {user_id}")
        result = _public_user(row)
        result["deleted_at"] = row["deleted_at"]
        result["team_ids"] = self.team_ids_for_user(result["id"])
        if include_secret:
            result["password_hash"] = row["password_hash"]
        return result

    def update_last_login(self, user_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
                (_now(), _now(), user_id),
            )

    def update_password(
        self,
        user_id: str,
        password_hash: str,
        *,
        must_change_password: bool = False,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET password_hash = ?, must_change_password = ?, updated_at = ?
                WHERE id = ?
                """,
                (password_hash, int(must_change_password), _now(), user_id),
            )
        return self.get_user_by_id(user_id)

    def create_session(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        user_agent: str = "",
        ip_address: str = "",
    ) -> dict[str, Any]:
        session_id = _new_id("sess")
        now = _now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_sessions
                    (id, user_id, token_hash, user_agent, ip_address,
                     created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    user_id,
                    token_hash,
                    user_agent[:500],
                    ip_address[:100],
                    now,
                    expires_at,
                ),
            )
        return {
            "id": session_id,
            "user_id": user_id,
            "created_at": now,
            "expires_at": expires_at,
        }

    def resolve_session(self, token_hash: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.*
                FROM user_sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                  AND s.revoked_at IS NULL
                  AND s.expires_at > ?
                  AND u.status = 'active'
                  AND u.deleted_at IS NULL
                """,
                (token_hash, _now()),
            ).fetchone()
        if row is None:
            return None
        result = _public_user(row)
        result["team_ids"] = self.team_ids_for_user(result["id"])
        return result

    def revoke_session(self, token_hash: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE user_sessions SET revoked_at = ? "
                "WHERE token_hash = ? AND revoked_at IS NULL",
                (_now(), token_hash),
            )

    def revoke_user_sessions(self, user_id: str, *, except_token_hash: str | None = None) -> None:
        now = _now()
        with self._connect() as conn:
            if except_token_hash:
                conn.execute(
                    """
                    UPDATE user_sessions SET revoked_at = ?
                    WHERE user_id = ? AND revoked_at IS NULL AND token_hash != ?
                    """,
                    (now, user_id, except_token_hash),
                )
            else:
                conn.execute(
                    """
                    UPDATE user_sessions SET revoked_at = ?
                    WHERE user_id = ? AND revoked_at IS NULL
                    """,
                    (now, user_id),
                )

    def count_active_admins(self) -> int:
        with self._connect() as conn:
            row = conn.execute("""
                SELECT count(*) FROM users
                WHERE role = 'admin' AND status = 'active' AND deleted_at IS NULL
                """).fetchone()
        return int(row[0])

    def list_users(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM users ORDER BY deleted_at IS NOT NULL, created_at DESC"
            ).fetchall()
        return [
            {
                **_public_user(row),
                "deleted_at": row["deleted_at"],
                "team_ids": self.team_ids_for_user(row["id"]),
            }
            for row in rows
        ]

    def update_user(
        self,
        user_id: str,
        *,
        display_name: str | None = None,
        role: str | None = None,
        status: str | None = None,
        can_review: bool | None = None,
        can_view_sensitive: bool | None = None,
    ) -> dict[str, Any]:
        fields: list[str] = []
        values: list[Any] = []
        if display_name is not None:
            fields.append("display_name = ?")
            values.append(display_name.strip())
        if role is not None:
            if role not in {"admin", "business"}:
                raise ValueError("role must be admin or business")
            fields.append("role = ?")
            values.append(role)
        if status is not None:
            if status not in {"active", "disabled"}:
                raise ValueError("status must be active or disabled")
            fields.append("status = ?")
            values.append(status)
        if can_review is not None:
            fields.append("can_review = ?")
            values.append(int(can_review))
        if can_view_sensitive is not None:
            fields.append("can_view_sensitive = ?")
            values.append(int(can_view_sensitive))
        if not fields:
            return self.get_user_by_id(user_id)
        fields.append("updated_at = ?")
        values.append(_now())
        values.append(user_id)
        with self._connect() as conn:
            result = conn.execute(
                f"UPDATE users SET {', '.join(fields)} WHERE id = ?",
                values,
            )
            if result.rowcount == 0:
                raise KeyError(f"Unknown user: {user_id}")
        return self.get_user_by_id(user_id)

    def soft_delete_user(self, user_id: str) -> dict[str, Any]:
        now = _now()
        with self._connect() as conn:
            result = conn.execute(
                """
                UPDATE users
                SET status = 'disabled', deleted_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, user_id),
            )
            if result.rowcount == 0:
                raise KeyError(f"Unknown user: {user_id}")
        return self.get_user_by_id(user_id)

    def count_active_admins_excluding(self, user_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT count(*) FROM users
                WHERE role = 'admin'
                  AND status = 'active'
                  AND deleted_at IS NULL
                  AND id != ?
                """,
                (user_id,),
            ).fetchone()
        return int(row[0])

    def team_ids_for_user(self, user_id: str) -> list[str]:
        """Return team memberships without exposing team administration data."""
        with self._connect() as conn:
            has_teams = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_members'"
            ).fetchone()
            if not has_teams:
                return []
            rows = conn.execute(
                "SELECT team_id FROM team_members WHERE user_id = ? ORDER BY team_id",
                (user_id,),
            ).fetchall()
        return [str(row[0]) for row in rows]
