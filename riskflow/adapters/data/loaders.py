"""Uniform loading and normalization for supported dataset formats."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Protocol

import pandas as pd

from riskflow.domain.dataset import CANONICAL_FIELD_ALIASES, DatasetFormat


class DatasetLoader(Protocol):
    """Minimal interface implemented by every file-format adapter."""

    format_name: DatasetFormat

    def discover_sources(self, path: Path) -> list[str]:
        """Return selectable tables or sheets."""

    def load(self, path: Path, source: str = "") -> pd.DataFrame:
        """Load a table-like frame."""


def validate_table_name(name: str) -> str:
    """Validate a SQLite table identifier before quoting it."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Unsafe table name: {name!r}")
    return name


class CsvLoader:
    format_name = DatasetFormat.CSV

    def discover_sources(self, path: Path) -> list[str]:
        return []

    def load(self, path: Path, source: str = "") -> pd.DataFrame:
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                return pd.read_csv(path, low_memory=False, encoding=encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError("CSV encoding is not supported")


class ExcelLoader:
    format_name = DatasetFormat.EXCEL

    def discover_sources(self, path: Path) -> list[str]:
        with pd.ExcelFile(path) as workbook:
            return list(workbook.sheet_names)

    def load(self, path: Path, source: str = "") -> pd.DataFrame:
        sources = self.discover_sources(path)
        sheet = source or (sources[0] if sources else 0)
        return pd.read_excel(path, sheet_name=sheet)


class PickleLoader:
    format_name = DatasetFormat.PICKLE

    def discover_sources(self, path: Path) -> list[str]:
        return []

    def load(self, path: Path, source: str = "") -> pd.DataFrame:
        frame = pd.read_pickle(path)
        if not isinstance(frame, pd.DataFrame):
            raise ValueError("Pickle must contain a pandas DataFrame")
        return frame


class SqliteLoader:
    format_name = DatasetFormat.SQLITE

    def discover_sources(self, path: Path) -> list[str]:
        with sqlite3.connect(path) as conn:
            rows = conn.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
                ORDER BY name
                """).fetchall()
        return [row[0] for row in rows]

    def load(self, path: Path, source: str = "") -> pd.DataFrame:
        sources = self.discover_sources(path)
        if not source and not sources:
            raise ValueError("SQLite file contains no user tables")
        table = validate_table_name(source or sources[0])
        with sqlite3.connect(path) as conn:
            return pd.read_sql_query(f'SELECT * FROM "{table}"', conn)


LOADERS: dict[DatasetFormat, DatasetLoader] = {
    DatasetFormat.CSV: CsvLoader(),
    DatasetFormat.EXCEL: ExcelLoader(),
    DatasetFormat.PICKLE: PickleLoader(),
    DatasetFormat.SQLITE: SqliteLoader(),
}


def build_loader(format_name: str | DatasetFormat) -> DatasetLoader:
    """Return the loader for a format name."""
    normalized = DatasetFormat(str(format_name))
    return LOADERS[normalized]


def normalize_credit_frame(
    frame: pd.DataFrame,
    field_mapping: dict[str, str] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Normalize a credit-risk wide table for the deterministic engine."""
    normalized = frame.copy()
    auto_generated: list[str] = []
    mapping = field_mapping or {}
    for semantic_name, source_column in mapping.items():
        canonical = CANONICAL_FIELD_ALIASES.get(semantic_name, semantic_name)
        if not source_column:
            continue
        if source_column not in normalized.columns:
            if source_column == canonical:
                continue
            raise ValueError(f"字段映射源列不存在: {source_column}")
        if source_column != canonical:
            if canonical in normalized.columns:
                raise ValueError(f"目标列 {canonical} 与映射列 {source_column} 同时存在")
            normalized = normalized.rename(columns={source_column: canonical})
    if "Y" not in normalized.columns:
        raise ValueError("数据集必须包含目标列 Y，或提供 target 字段映射")
    normalized["Y"] = pd.to_numeric(normalized["Y"], errors="coerce")
    if "customer_id" not in normalized.columns:
        normalized["customer_id"] = [f"row_{index:08d}" for index in range(1, len(normalized) + 1)]
        auto_generated.append("customer_id")
    if "application_date" in normalized.columns:
        normalized["application_date"] = pd.to_datetime(
            normalized["application_date"], errors="coerce"
        )
    if "sample_split" not in normalized.columns:
        normalized = assign_time_splits(normalized)
        auto_generated.append("sample_split")
    normalized["sample_split"] = normalized["sample_split"].astype(str).str.lower()
    if "application_date" in normalized.columns and "vintage_month" not in normalized.columns:
        normalized["vintage_month"] = normalized["application_date"].dt.strftime("%Y-%m")
        auto_generated.append("vintage_month")
    for column in normalized.select_dtypes(include=["datetime64[ns]"]).columns:
        normalized[column] = normalized[column].dt.strftime("%Y-%m-%d")
    profile = profile_frame(normalized)
    profile["auto_generated"] = auto_generated
    return normalized, profile


def assign_time_splits(frame: pd.DataFrame) -> pd.DataFrame:
    """Assign deterministic 70/15/15 train/valid/oot splits."""
    result = frame.copy()
    if "application_date" in result.columns:
        result = result.sort_values("application_date", kind="stable").reset_index(drop=True)
    count = len(result)
    train_end = int(count * 0.70)
    valid_end = int(count * 0.85)
    result["sample_split"] = "train"
    result.loc[result.index >= train_end, "sample_split"] = "valid"
    result.loc[result.index >= valid_end, "sample_split"] = "oot"
    return result


def field_dictionary_from_frame(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Infer an editable field dictionary from uploaded columns."""
    metadata = {
        "Y",
        "customer_id",
        "application_date",
        "sample_split",
        "vintage_month",
        "sample_id",
    }
    fields: list[dict[str, Any]] = []
    for column in frame.columns:
        if column == "Y":
            category = "target"
            time_semantics = "label_window"
        elif column in metadata:
            category = "metadata"
            time_semantics = "application_time"
        elif str(column).lower().startswith(("pboc_", "cifs_")):
            category = "pboc"
            time_semantics = "application_time"
        else:
            category = "uploaded"
            time_semantics = "application_time"
        fields.append(
            {
                "name": str(column),
                "category": category,
                "dtype": _dtype_name(frame[column]),
                "description": str(column),
                "direction": "neutral",
                "is_pboc": category == "pboc",
                "is_risk_feature": column not in metadata,
                "time_semantics": time_semantics,
            }
        )
    return fields


def quality_summary_from_frame(frame: pd.DataFrame) -> dict[str, Any]:
    """Build the dataset quality summary shown in the UI."""
    rows = int(len(frame))
    bad = int((frame["Y"] == 1).sum()) if "Y" in frame.columns else 0
    unknown = int((~frame["Y"].isin([0, 1])).sum()) if "Y" in frame.columns else rows
    distinct = (
        int(frame["customer_id"].nunique(dropna=True)) if "customer_id" in frame.columns else rows
    )
    splits = []
    if "sample_split" in frame.columns:
        grouped = frame.groupby("sample_split", dropna=False)["Y"].agg(["size", "mean"])
        splits = [
            {
                "split": str(name),
                "rows": int(values["size"]),
                "bad_rate": float(values["mean"] or 0.0),
            }
            for name, values in grouped.iterrows()
        ]
    return {
        "rows": rows,
        "distinct_customers": distinct,
        "duplicate_customer_rows": rows - distinct,
        "unknown_target": unknown,
        "bad": bad,
        "bad_rate": bad / rows if rows else 0.0,
        "missing": {
            "monthly_income": _missing_count(frame, "monthly_income"),
            "device_age_days": _missing_count(frame, "device_age_days"),
            "pboc_credit_score": _missing_count(frame, "pboc_credit_score"),
        },
        "start_date": _date_boundary(frame, "min"),
        "end_date": _date_boundary(frame, "max"),
        "splits": splits,
    }


def profile_frame(frame: pd.DataFrame) -> dict[str, Any]:
    """Return a compact frame profile used for storage metadata."""
    quality = quality_summary_from_frame(frame)
    return {
        **quality,
        "columns": [str(column) for column in frame.columns],
        "column_count": int(len(frame.columns)),
        "splits": {item["split"]: item for item in quality["splits"]},
    }


def _dtype_name(series: pd.Series) -> str:
    if pd.api.types.is_integer_dtype(series):
        return "INTEGER"
    if pd.api.types.is_float_dtype(series):
        return "REAL"
    if pd.api.types.is_bool_dtype(series):
        return "INTEGER"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "DATETIME"
    return "TEXT"


def _missing_count(frame: pd.DataFrame, column: str) -> int:
    return int(frame[column].isna().sum()) if column in frame.columns else 0


def _date_boundary(frame: pd.DataFrame, operation: str) -> str | None:
    if "application_date" not in frame.columns:
        return None
    dates = pd.to_datetime(frame["application_date"], errors="coerce").dropna()
    if dates.empty:
        return None
    value = dates.min() if operation == "min" else dates.max()
    return value.strftime("%Y-%m-%d")
