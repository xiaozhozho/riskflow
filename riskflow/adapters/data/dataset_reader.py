"""Read API exposed by a normalized managed dataset."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from riskflow.adapters.data.loaders import validate_table_name


class ManagedDatasetReader:
    """Backtest-facing reader for one normalized dataset."""

    def __init__(self, normalized_path: str | Path, metadata: dict[str, Any]) -> None:
        self.normalized_path = Path(normalized_path)
        self.metadata = metadata
        self.table_name = validate_table_name(
            str(metadata.get("normalized_table") or "dataset_data")
        )
        self._snapshot_hash: str | None = None

    def load_frame(self) -> pd.DataFrame:
        with sqlite3.connect(self.normalized_path) as conn:
            return pd.read_sql_query(f'SELECT * FROM "{self.table_name}"', conn)

    @property
    def fields(self) -> list[dict[str, Any]]:
        return _json_value(
            self.metadata.get("schema_json") or self.metadata.get("schema"),
            [],
        )

    def info(self) -> dict[str, Any]:
        profile = _json_value(
            self.metadata.get("profile_json") or self.metadata.get("profile"),
            {},
        )
        return {
            "id": self.metadata.get("id", ""),
            "rows": int(profile.get("rows", 0)),
            "bad": int(profile.get("bad", 0)),
            "bad_rate": float(profile.get("bad_rate", 0.0)),
            "start_date": profile.get("start_date"),
            "end_date": profile.get("end_date"),
            "splits": profile.get("splits", []),
        }

    def quality_summary(self) -> dict[str, Any]:
        return _json_value(
            self.metadata.get("quality_json") or self.metadata.get("quality"),
            {},
        )

    def snapshot_hash(self) -> str:
        if self._snapshot_hash is None:
            self._snapshot_hash = hashlib.sha256(self.normalized_path.read_bytes()).hexdigest()
        return self._snapshot_hash


def _json_value(value: Any, default: Any) -> Any:
    if value is None or value == "":
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return value
