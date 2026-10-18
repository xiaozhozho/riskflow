"""SQLite persistence for reusable rule-library entries."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from riskflow.domain.policy import normalize_node_type


def _storage_action(node_type: str) -> str:
    """Map branch to the legacy pass slot allowed by the existing schema."""
    canonical = normalize_node_type(node_type).value
    return "pass" if canonical == "branch" else canonical


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _decode(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    record["node_type"] = normalize_node_type(record.pop("action")).value
    record["condition"] = json.loads(record.pop("condition_json"))
    record["tags"] = json.loads(record.pop("tags_json") or "[]")
    return record


class RuleStore:
    """Persist atomic reusable rules."""

    def __init__(self, path: str | Path) -> None:
        from riskflow.adapters.persistence.migrations import apply_migrations

        self.path = Path(path)
        apply_migrations(self.path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def create(
        self,
        *,
        owner_user_id: str,
        name: str,
        description: str,
        category: str,
        node_type: str,
        condition: dict[str, Any],
        expr: str | None,
        reason_code: str,
        tags: list[str],
        visibility: str,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        rule_id = f"rule_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO rule_library
                    (id, owner_user_id, name, description, category, action,
                     condition_json, expr, reason_code, tags_json, visibility,
                     team_id, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    rule_id,
                    owner_user_id,
                    name,
                    description,
                    category,
                    _storage_action(node_type),
                    json.dumps(condition, ensure_ascii=False, sort_keys=True),
                    expr,
                    reason_code,
                    json.dumps(tags, ensure_ascii=False),
                    visibility,
                    team_id,
                    now,
                    now,
                ),
            )
        return self.get(rule_id)

    def get(self, rule_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM rule_library WHERE id = ?",
                (rule_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown rule: {rule_id}")
        return _decode(row)

    def list_all(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM rule_library ORDER BY created_at DESC").fetchall()
        return [_decode(row) for row in rows]

    def update(
        self,
        rule_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        category: str | None = None,
        node_type: str | None = None,
        condition: dict[str, Any] | None = None,
        expr: str | None = None,
        reason_code: str | None = None,
        tags: list[str] | None = None,
        visibility: str | None = None,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        fields: list[str] = []
        values: list[Any] = []
        mapping = {
            "name": name,
            "description": description,
            "category": category,
            "action": _storage_action(node_type) if node_type is not None else None,
            "expr": expr,
            "reason_code": reason_code,
            "visibility": visibility,
            "team_id": team_id,
        }
        for column, value in mapping.items():
            if value is not None:
                fields.append(f"{column} = ?")
                values.append(value)
        if condition is not None:
            fields.append("condition_json = ?")
            values.append(json.dumps(condition, ensure_ascii=False, sort_keys=True))
        if tags is not None:
            fields.append("tags_json = ?")
            values.append(json.dumps(tags, ensure_ascii=False))
        if not fields:
            return self.get(rule_id)
        fields.append("updated_at = ?")
        values.extend([_now(), rule_id])
        with self._connect() as conn:
            result = conn.execute(
                f"UPDATE rule_library SET {', '.join(fields)} WHERE id = ?",
                values,
            )
            if result.rowcount == 0:
                raise KeyError(f"Unknown rule: {rule_id}")
        return self.get(rule_id)

    def soft_delete(self, rule_id: str) -> dict[str, Any]:
        now = _now()
        with self._connect() as conn:
            result = conn.execute(
                """
                UPDATE rule_library
                SET status = 'archived', deleted_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, rule_id),
            )
            if result.rowcount == 0:
                raise KeyError(f"Unknown rule: {rule_id}")
        return self.get(rule_id)
