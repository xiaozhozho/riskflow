"""Uniform dataset loader and normalization tests."""

from __future__ import annotations

import sqlite3

import pandas as pd
import pytest

from riskflow.adapters.data.loaders import (
    CsvLoader,
    ExcelLoader,
    PickleLoader,
    SqliteLoader,
    build_loader,
    normalize_credit_frame,
)


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Y": [0, 1, 0, 0, 1, 0],
            "score": [620, 480, 700, 650, 510, 590],
            "application_date": pd.date_range("2024-01-01", periods=6),
            "monthly_income": [12000, None, 18000, 9000, 8000, 11000],
        }
    )


def _make_dataset_file(tmp_path, format_name):
    frame = _frame()
    path = tmp_path / f"dataset.{format_name}"
    source = ""
    if format_name == "csv":
        path = path.with_suffix(".csv")
        frame.to_csv(path, index=False)
    elif format_name == "excel":
        path = path.with_suffix(".xlsx")
        frame.to_excel(path, index=False, sheet_name="data")
        source = "data"
    elif format_name == "pickle":
        path = path.with_suffix(".pkl")
        frame.to_pickle(path)
    elif format_name == "sqlite":
        path = path.with_suffix(".db")
        with sqlite3.connect(path) as conn:
            frame.to_sql("dataset_data", conn, index=False)
        source = "dataset_data"
    else:  # pragma: no cover - parameter guard
        raise AssertionError(format_name)
    return path, source


@pytest.mark.parametrize("format_name", ["csv", "excel", "pickle", "sqlite"])
def test_all_formats_load_same_frame(tmp_path, format_name) -> None:
    path, source = _make_dataset_file(tmp_path, format_name)

    frame = build_loader(format_name).load(path, source)
    normalized, profile = normalize_credit_frame(frame)

    assert "Y" in normalized.columns
    assert "customer_id" in normalized.columns
    assert "sample_split" in normalized.columns
    assert "vintage_month" in normalized.columns
    assert profile["rows"] == 6
    assert profile["bad"] == 2
    assert set(profile["splits"]) == {"train", "valid", "oot"}


def test_excel_and_sqlite_discover_sources(tmp_path) -> None:
    excel_path, _ = _make_dataset_file(tmp_path, "excel")
    sqlite_path, _ = _make_dataset_file(tmp_path, "sqlite")

    assert ExcelLoader().discover_sources(excel_path) == ["data"]
    assert SqliteLoader().discover_sources(sqlite_path) == ["dataset_data"]


def test_missing_target_is_rejected() -> None:
    with pytest.raises(ValueError, match="Y"):
        normalize_credit_frame(pd.DataFrame({"score": [600]}))


def test_normalization_generates_fields_for_minimal_frame() -> None:
    normalized, profile = normalize_credit_frame(
        pd.DataFrame({"Y": [0, 1, 0, 1], "score": [600, 500, 700, 550]})
    )

    assert normalized["customer_id"].tolist() == [
        "row_00000001",
        "row_00000002",
        "row_00000003",
        "row_00000004",
    ]
    assert normalized["sample_split"].value_counts().to_dict() == {
        "train": 2,
        "valid": 1,
        "oot": 1,
    }
    assert profile["unknown_target"] == 0


def test_csv_and_pickle_loader_types_are_available() -> None:
    assert isinstance(CsvLoader(), CsvLoader)
    assert isinstance(PickleLoader(), PickleLoader)
