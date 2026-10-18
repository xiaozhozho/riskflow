"""SQLite persistence for strategy records and immutable versions."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class StrategyStore:
    """Persist strategy metadata and version snapshots."""

    def __init__(self, path: str | Path) -> None:
        from riskflow.adapters.persistence.migrations import apply_migrations

        self.path = Path(path)
        apply_migrations(self.path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def create_with_version(
        self,
        *,
        owner_user_id: str,
        name: str,
        description: str,
        in_library: bool,
        visibility: str,
        version: str,
        revision: int,
        spec: dict[str, Any],
        spec_hash: str,
        source_draft_id: str,
        source_revision: int,
        created_by_user_id: str,
        created_by_name: str,
    ) -> dict[str, Any]:
        strategy_id = f"strategy_{uuid.uuid4().hex[:12]}"
        version_id = f"strategy_version_{uuid.uuid4().hex[:12]}"
        now = _now()
        strategy_spec = json.dumps(spec, ensure_ascii=False, sort_keys=True)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO strategies
                    (id, owner_user_id, name, description, in_library,
                     visibility, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    strategy_id,
                    owner_user_id,
                    name,
                    description,
                    int(in_library),
                    visibility,
                    now,
                    now,
                ),
            )
            self._insert_version(
                conn,
                version_id=version_id,
                strategy_id=strategy_id,
                version=version,
                revision=revision,
                spec_json=strategy_spec,
                spec_hash=spec_hash,
                source_draft_id=source_draft_id,
                source_revision=source_revision,
                created_by_user_id=created_by_user_id,
                created_by_name=created_by_name,
                created_at=now,
            )
            conn.execute(
                "UPDATE strategies SET current_version_id = ? WHERE id = ?",
                (version_id, strategy_id),
            )
        return self.get(strategy_id)

    def add_version(
        self,
        strategy_id: str,
        *,
        version: str,
        revision: int,
        spec: dict[str, Any],
        spec_hash: str,
        source_draft_id: str,
        source_revision: int,
        created_by_user_id: str,
        created_by_name: str,
    ) -> dict[str, Any]:
        version_id = f"strategy_version_{uuid.uuid4().hex[:12]}"
        now = _now()
        try:
            with self._connect() as conn:
                self._insert_version(
                    conn,
                    version_id=version_id,
                    strategy_id=strategy_id,
                    version=version,
                    revision=revision,
                    spec_json=json.dumps(spec, ensure_ascii=False, sort_keys=True),
                    spec_hash=spec_hash,
                    source_draft_id=source_draft_id,
                    source_revision=source_revision,
                    created_by_user_id=created_by_user_id,
                    created_by_name=created_by_name,
                    created_at=now,
                )
                conn.execute(
                    "UPDATE strategies SET current_version_id = ?, updated_at = ? WHERE id = ?",
                    (version_id, now, strategy_id),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("Strategy version already exists") from error
        return self.get_version(version_id)

    def get(self, strategy_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT s.*, u.username AS owner_username,
                       u.display_name AS owner_display_name,
                       u.role AS owner_role
                FROM strategies s
                JOIN users u ON u.id = s.owner_user_id
                WHERE s.id = ?
                """,
                (strategy_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown strategy: {strategy_id}")
        return _decode_strategy(row)

    def list_all(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT s.*, u.username AS owner_username,
                       u.display_name AS owner_display_name,
                       u.role AS owner_role
                FROM strategies s
                JOIN users u ON u.id = s.owner_user_id
                ORDER BY s.updated_at DESC
                """).fetchall()
        return [_decode_strategy(row) for row in rows]

    def get_version(self, version_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM strategy_versions WHERE id = ?",
                (version_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown strategy version: {version_id}")
        return _decode_version(row, include_spec=True)

    def list_versions(self, strategy_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM strategy_versions
                WHERE strategy_id = ?
                ORDER BY created_at DESC, version DESC
                """,
                (strategy_id,),
            ).fetchall()
        return [_decode_version(row, include_spec=False) for row in rows]

    def update(
        self,
        strategy_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        in_library: bool | None = None,
        visibility: str | None = None,
    ) -> dict[str, Any]:
        fields: list[str] = []
        values: list[Any] = []
        for column, value in (
            ("name", name),
            ("description", description),
            ("visibility", visibility),
        ):
            if value is not None:
                fields.append(f"{column} = ?")
                values.append(value)
        if in_library is not None:
            fields.append("in_library = ?")
            values.append(int(in_library))
        if not fields:
            return self.get(strategy_id)
        fields.append("updated_at = ?")
        values.extend([_now(), strategy_id])
        with self._connect() as conn:
            result = conn.execute(
                f"UPDATE strategies SET {', '.join(fields)} WHERE id = ?",
                values,
            )
            if result.rowcount == 0:
                raise KeyError(f"Unknown strategy: {strategy_id}")
        return self.get(strategy_id)

    def soft_delete(self, strategy_id: str) -> dict[str, Any]:
        now = _now()
        with self._connect() as conn:
            result = conn.execute(
                """
                UPDATE strategies
                SET status = 'retired', deleted_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, strategy_id),
            )
            if result.rowcount == 0:
                raise KeyError(f"Unknown strategy: {strategy_id}")
        return self.get(strategy_id)

    def _insert_version(
        self,
        conn: sqlite3.Connection,
        *,
        version_id: str,
        strategy_id: str,
        version: str,
        revision: int,
        spec_json: str,
        spec_hash: str,
        source_draft_id: str,
        source_revision: int,
        created_by_user_id: str,
        created_by_name: str,
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO strategy_versions
                (id, strategy_id, version, revision, spec_json, spec_hash,
                 source_draft_id, source_revision, created_by_user_id,
                 created_by_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                strategy_id,
                version,
                revision,
                spec_json,
                spec_hash,
                source_draft_id,
                source_revision,
                created_by_user_id,
                created_by_name,
                created_at,
            ),
        )


def _decode_strategy(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    record["in_library"] = bool(record["in_library"])
    record["owner"] = {
        "id": record.pop("owner_user_id"),
        "username": record.pop("owner_username"),
        "display_name": record.pop("owner_display_name"),
        "role": record.pop("owner_role"),
    }
    return record


def _decode_version(row: sqlite3.Row, *, include_spec: bool) -> dict[str, Any]:
    record = dict(row)
    spec_json = record.pop("spec_json")
    if include_spec:
        record["spec"] = json.loads(spec_json)
    return record
