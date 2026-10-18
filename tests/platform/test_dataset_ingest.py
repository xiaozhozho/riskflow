"""Dataset ingestion subprocess and normalized-reader tests."""

from __future__ import annotations

import json
import sqlite3

import pandas as pd
import pytest

from riskflow.adapters.data.dataset_reader import ManagedDatasetReader
from riskflow.adapters.data.ingest_worker import process_dataset


def _source_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Y": [0, 1, 0, 1, 0, 0],
            "score": [620, 480, 700, 510, 590, 650],
            "application_date": pd.date_range("2024-01-01", periods=6),
        }
    )


def test_ingest_creates_normalized_sqlite_and_reader(tmp_path) -> None:
    source = tmp_path / "data.csv"
    normalized = tmp_path / "normalized.sqlite"
    _source_frame().to_csv(source, index=False)

    result = process_dataset(
        source_path=source,
        normalized_path=normalized,
        format_name="csv",
        source_name="",
        timeout=30,
    )

    assert result["rows"] == 6
    assert result["columns"] == 6
    assert result["profile"]["bad"] == 2
    assert result["quality"]["unknown_target"] == 0
    metadata = {
        "normalized_table": "dataset_data",
        "schema_json": json.dumps(result["fields"], ensure_ascii=False),
        "profile_json": json.dumps(result["profile"], ensure_ascii=False),
        "quality_json": json.dumps(result["quality"], ensure_ascii=False),
        "checksum_sha256": "abc",
    }
    reader = ManagedDatasetReader(normalized, metadata)
    frame = reader.load_frame()
    assert len(frame) == 6
    assert reader.fields[0]["name"] == "Y"
    assert reader.info()["rows"] == 6
    assert reader.quality_summary()["bad"] == 2

    with sqlite3.connect(normalized) as conn:
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    assert ("dataset_data",) in tables


def test_invalid_file_fails_without_leaving_partial_sqlite(tmp_path) -> None:
    source = tmp_path / "broken.csv"
    source.write_text("Y,score\n0,600\n1,500\n", encoding="utf-8")
    normalized = tmp_path / "normalized.sqlite"

    with pytest.raises(ValueError):
        process_dataset(
            source_path=source,
            normalized_path=normalized,
            format_name="pickle",
            source_name="",
            timeout=30,
        )

    assert not normalized.exists()
