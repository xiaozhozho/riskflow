"""SQLite persistence for teams and team membership."""

from __future__ import annotations

import datetime as dt
import sqlite3
import uuid
from pathlib import Path
from typing import Any


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class TeamStore:
    """Persist organization teams without coupling them to a specific resource."""

    def __init__(self, path: str | Path) -> None:
        from riskflow.adapters.persistence.migrations import apply_migrations

        self.path = Path(path)
        apply_migrations(self.path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def create(self, *, name: str, description: str, owner_user_id: str) -> dict[str, Any]:
        team_id = f"team_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO teams
                    (id, name, description, owner_user_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (team_id, name.strip(), description.strip(), owner_user_id, now, now),
            )
            conn.execute(
                """
                INSERT INTO team_members(team_id, user_id, member_role, created_at)
                VALUES (?, ?, 'owner', ?)
                """,
                (team_id, owner_user_id, now),
            )
        return self.get(team_id)

    def get(self, team_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT t.*, u.display_name AS owner_name,
                       (SELECT count(*) FROM team_members m WHERE m.team_id=t.id) AS member_count
                FROM teams t
                JOIN users u ON u.id=t.owner_user_id
                WHERE t.id=?
                """,
                (team_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown team: {team_id}")
        return dict(row)

    def list_all(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT t.*, u.display_name AS owner_name,
                       (SELECT count(*) FROM team_members m WHERE m.team_id=t.id) AS member_count
                FROM teams t
                JOIN users u ON u.id=t.owner_user_id
                WHERE t.deleted_at IS NULL
                ORDER BY t.created_at DESC
                """).fetchall()
        return [dict(row) for row in rows]

    def members(self, team_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.team_id, m.user_id, m.member_role, m.created_at,
                       u.username, u.display_name, u.role, u.status
                FROM team_members m
                JOIN users u ON u.id=m.user_id
                WHERE m.team_id=?
                ORDER BY m.member_role='owner' DESC, u.username
                """,
                (team_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_member(self, team_id: str, user_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO team_members
                    (team_id, user_id, member_role, created_at)
                VALUES (?, ?, 'member', ?)
                """,
                (team_id, user_id, _now()),
            )

    def remove_member(self, team_id: str, user_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                DELETE FROM team_members
                WHERE team_id=? AND user_id=? AND member_role!='owner'
                """,
                (team_id, user_id),
            )

    def team_ids_for_user(self, user_id: str) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT team_id FROM team_members WHERE user_id=?",
                (user_id,),
            ).fetchall()
        return {str(row[0]) for row in rows}
