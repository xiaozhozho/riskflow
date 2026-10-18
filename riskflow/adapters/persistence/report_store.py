"""SQLite persistence for report snapshots, comments, and schedules."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class ReportStore:
    """Persist immutable report read models and their collaboration metadata."""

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
        run_id: str,
        strategy_id: str | None,
        strategy_version_id: str | None,
        title: str,
        template: str,
        visibility: str,
        team_id: str | None,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        report_id = f"report_{uuid.uuid4().hex[:12]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO report_snapshots
                    (id, owner_user_id, run_id, strategy_id, strategy_version_id,
                     title, template, visibility, team_id, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    owner_user_id,
                    run_id,
                    strategy_id,
                    strategy_version_id,
                    title.strip(),
                    template,
                    visibility,
                    team_id,
                    json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str),
                    _now(),
                ),
            )
        return self.get(report_id)

    def get(self, report_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM report_snapshots WHERE id = ?",
                (report_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown report: {report_id}")
        return _decode_report(row)

    def list_all(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM report_snapshots ORDER BY created_at DESC"
            ).fetchall()
        return [_decode_report(row) for row in rows]

    def add_comment(
        self,
        *,
        report_id: str,
        user_id: str,
        user_name: str,
        content: str,
    ) -> dict[str, Any]:
        comment_id = f"report_comment_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO report_comments
                    (id, report_id, user_id, user_name, content, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (comment_id, report_id, user_id, user_name, content.strip(), now),
            )
        return {
            "id": comment_id,
            "report_id": report_id,
            "user_id": user_id,
            "user_name": user_name,
            "content": content.strip(),
            "created_at": now,
        }

    def list_comments(self, report_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM report_comments
                WHERE report_id = ?
                ORDER BY created_at, id
                """,
                (report_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_schedule(
        self,
        *,
        owner_user_id: str,
        report_id: str,
        name: str,
        cadence: str,
        recipients: list[str],
    ) -> dict[str, Any]:
        schedule_id = f"report_schedule_{uuid.uuid4().hex[:12]}"
        now = _now()
        next_run = _next_run(cadence)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO report_schedules
                    (id, owner_user_id, report_id, name, cadence,
                     recipients_json, enabled, next_run_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    schedule_id,
                    owner_user_id,
                    report_id,
                    name.strip(),
                    cadence,
                    json.dumps(recipients, ensure_ascii=False),
                    next_run,
                    now,
                    now,
                ),
            )
        return self.get_schedule(schedule_id)

    def get_schedule(self, schedule_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM report_schedules WHERE id = ?",
                (schedule_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown report schedule: {schedule_id}")
        return _decode_schedule(row)

    def list_schedules(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM report_schedules ORDER BY created_at DESC"
            ).fetchall()
        return [_decode_schedule(row) for row in rows]


def _decode_report(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    record["payload"] = json.loads(record.pop("payload_json") or "{}")
    record["version_snapshot"] = record["payload"].get("version_snapshot", {})
    return record


def _decode_schedule(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    record["recipients"] = json.loads(record.pop("recipients_json") or "[]")
    record["enabled"] = bool(record["enabled"])
    return record


def _next_run(cadence: str) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    days = {"daily": 1, "weekly": 7, "monthly": 30}.get(cadence, 30)
    return (now + dt.timedelta(days=days)).isoformat(timespec="seconds")
