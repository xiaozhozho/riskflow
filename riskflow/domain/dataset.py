"""Dataset formats and normalized metadata value objects."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any


class DatasetFormat(str, Enum):
    """Supported uploaded dataset formats."""

    SQLITE = "sqlite"
    CSV = "csv"
    PICKLE = "pickle"
    EXCEL = "excel"


FORMAT_SUFFIXES: dict[str, DatasetFormat] = {
    ".db": DatasetFormat.SQLITE,
    ".sqlite": DatasetFormat.SQLITE,
    ".csv": DatasetFormat.CSV,
    ".pkl": DatasetFormat.PICKLE,
    ".pickle": DatasetFormat.PICKLE,
    ".xlsx": DatasetFormat.EXCEL,
    ".xls": DatasetFormat.EXCEL,
}

CANONICAL_FIELD_ALIASES: dict[str, str] = {
    "target": "Y",
    "key": "customer_id",
    "application_date": "application_date",
    "split": "sample_split",
    "vintage_month": "vintage_month",
}


def default_label_spec() -> dict[str, Any]:
    """Return the editable default label contract shown to data owners."""
    return {
        "target_column": "Y",
        "definition": "Y=1：贷款后 12 个月内出现逾期 2 期及以上",
        "performance_window_months": 12,
        "dpd_threshold": 2,
        "exclusions": "",
    }


def default_field_mapping() -> dict[str, str]:
    """Return the canonical mapping used when source columns already conform."""
    return {key: value for key, value in CANONICAL_FIELD_ALIASES.items()}


def detect_dataset_format(filename: str | Path) -> DatasetFormat:
    """Detect a supported dataset format from the file suffix."""
    suffix = Path(filename).suffix.lower()
    try:
        return FORMAT_SUFFIXES[suffix]
    except KeyError as error:
        raise ValueError(f"Unsupported dataset format: {suffix or 'none'}") from error
