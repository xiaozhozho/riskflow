"""Dataset formats and normalized metadata value objects."""

from __future__ import annotations

from enum import Enum
from pathlib import Path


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


def detect_dataset_format(filename: str | Path) -> DatasetFormat:
    """Detect a supported dataset format from the file suffix."""
    suffix = Path(filename).suffix.lower()
    try:
        return FORMAT_SUFFIXES[suffix]
    except KeyError as error:
        raise ValueError(f"Unsupported dataset format: {suffix or 'none'}") from error
