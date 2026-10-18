"""SQLite metadata store for managed wide-table datasets."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from riskflow.adapters.data.loaders import validate_table_name
from riskflow.domain.dataset import default_field_mapping, default_label_spec


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


class DatasetStore:
    """Persist dataset metadata while keeping large data outside SQLite."""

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

    def create_processing(
        self,
        *,
        owner_user_id: str,
        name: str,
        format_name: str,
        original_filename: str,
        storage_path: str,
        normalized_path: str,
        checksum_sha256: str,
        size_bytes: int,
        visibility: str,
        source_name: str = "",
        dataset_id: str | None = None,
        field_mapping: dict[str, str] | None = None,
        label_spec: dict[str, Any] | None = None,
        sensitive_columns: list[str] | None = None,
        contract_status: str = "draft",
        team_id: str | None = None,
    ) -> dict[str, Any]:
        dataset_id = dataset_id or f"data_{uuid.uuid4().hex[:12]}"
        now = _now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO datasets
                    (id, owner_user_id, name, format, original_filename,
                     storage_path, normalized_path, source_name,
                     checksum_sha256, size_bytes, visibility, status,
                     field_mapping_json, label_spec_json, sensitive_columns_json,
                     contract_status, team_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'processing', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset_id,
                    owner_user_id,
                    name.strip(),
                    format_name,
                    original_filename,
                    storage_path,
                    normalized_path,
                    source_name,
                    checksum_sha256,
                    int(size_bytes),
                    visibility,
                    _json(field_mapping or default_field_mapping()),
                    _json(label_spec or default_label_spec()),
                    _json(sensitive_columns or []),
                    contract_status,
                    team_id,
                    now,
                    now,
                ),
            )
        return self.get(dataset_id)

    def mark_ready(self, dataset_id: str, result: dict[str, Any]) -> dict[str, Any]:
        profile = result.get("profile", {})
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE datasets
                SET status = 'ready', row_count = ?, column_count = ?,
                    source_name = ?, available_sources_json = ?,
                    normalized_table = ?, schema_json = ?, profile_json = ?,
                    quality_json = ?, field_mapping_json = ?,
                    label_spec_json = ?, sensitive_columns_json = ?,
                    auto_generated_json = ?, error_message = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    int(result.get("rows", 0)),
                    int(result.get("columns", 0)),
                    str(result.get("source_name", "")),
                    _json(result.get("available_sources", [])),
                    validate_table_name(str(result.get("normalized_table", "dataset_data"))),
                    _json(result.get("fields", [])),
                    _json(profile),
                    _json(result.get("quality", {})),
                    _json(result.get("field_mapping", default_field_mapping())),
                    _json(result.get("label_spec", default_label_spec())),
                    _json(result.get("sensitive_columns", [])),
                    _json(result.get("auto_generated", [])),
                    _now(),
                    dataset_id,
                ),
            )
        return self.get(dataset_id)

    def mark_error(self, dataset_id: str, message: str) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE datasets
                SET status = 'error', error_message = ?, updated_at = ?
                WHERE id = ?
                """,
                (message[:1000], _now(), dataset_id),
            )
        return self.get(dataset_id)

    def get(self, dataset_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM datasets WHERE id = ?",
                (dataset_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown dataset: {dataset_id}")
        return _decode(row)

    def list_all(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM datasets ORDER BY created_at DESC").fetchall()
        return [_decode(row) for row in rows]

    def update_metadata(
        self,
        dataset_id: str,
        *,
        name: str | None = None,
        visibility: str | None = None,
        source_name: str | None = None,
        status: str | None = None,
        label_spec: dict[str, Any] | None = None,
        field_mapping: dict[str, str] | None = None,
        sensitive_columns: list[str] | None = None,
        contract_status: str | None = None,
        contract_confirmed_by_user_id: str | None = None,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        fields: list[str] = []
        values: list[Any] = []
        if name is not None:
            fields.append("name = ?")
            values.append(name.strip())
        if visibility is not None:
            if visibility not in {"private", "shared"}:
                raise ValueError("visibility must be private or shared")
            fields.append("visibility = ?")
            values.append(visibility)
        if source_name is not None:
            fields.append("source_name = ?")
            values.append(source_name)
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if team_id is not None:
            fields.append("team_id = ?")
            values.append(team_id)
        if label_spec is not None:
            fields.append("label_spec_json = ?")
            values.append(_json(label_spec))
        if field_mapping is not None:
            fields.append("field_mapping_json = ?")
            values.append(_json(field_mapping))
        if sensitive_columns is not None:
            fields.append("sensitive_columns_json = ?")
            values.append(_json(sensitive_columns))
        if contract_status is not None:
            fields.append("contract_status = ?")
            values.append(contract_status)
            if contract_status == "confirmed":
                fields.extend(
                    [
                        "contract_confirmed_at = ?",
                        "contract_confirmed_by_user_id = ?",
                    ]
                )
                values.extend([_now(), contract_confirmed_by_user_id])
        if not fields:
            return self.get(dataset_id)
        fields.append("updated_at = ?")
        values.append(_now())
        values.append(dataset_id)
        with self._connect() as conn:
            result = conn.execute(
                f"UPDATE datasets SET {', '.join(fields)} WHERE id = ?",
                values,
            )
            if result.rowcount == 0:
                raise KeyError(f"Unknown dataset: {dataset_id}")
        return self.get(dataset_id)

    def soft_delete(self, dataset_id: str) -> dict[str, Any]:
        now = _now()
        with self._connect() as conn:
            result = conn.execute(
                """
                UPDATE datasets
                SET status = 'deleted', deleted_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, dataset_id),
            )
            if result.rowcount == 0:
                raise KeyError(f"Unknown dataset: {dataset_id}")
        return self.get(dataset_id)

    def preview(self, dataset_id: str, limit: int = 20) -> list[dict[str, Any]]:
        record = self.get(dataset_id)
        table = validate_table_name(record["normalized_table"])
        with sqlite3.connect(record["normalized_path"]) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f'SELECT * FROM "{table}" ORDER BY rowid LIMIT ?',
                (max(1, min(limit, 100)),),
            ).fetchall()
        return [dict(row) for row in rows]


def _decode(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    record["available_sources"] = json.loads(record.pop("available_sources_json") or "[]")
    record["schema"] = json.loads(record.pop("schema_json") or "[]")
    record["profile"] = json.loads(record.pop("profile_json") or "{}")
    record["quality"] = json.loads(record.pop("quality_json") or "{}")
    record["label_spec"] = {
        **default_label_spec(),
        **json.loads(record.pop("label_spec_json") or "{}"),
    }
    record["field_mapping"] = {
        **default_field_mapping(),
        **json.loads(record.pop("field_mapping_json") or "{}"),
    }
    record["sensitive_columns"] = json.loads(record.pop("sensitive_columns_json") or "[]")
    record["auto_generated"] = json.loads(record.pop("auto_generated_json") or "[]")
    return record


def public_dataset(record: dict[str, Any]) -> dict[str, Any]:
    """Remove filesystem paths before returning a dataset."""
    hidden = {"storage_path", "normalized_path"}
    return {key: value for key, value in record.items() if key not in hidden}
