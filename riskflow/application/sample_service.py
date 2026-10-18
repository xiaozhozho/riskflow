"""Read-only sample and field-catalog access."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd


class SampleService:
    """Load the synthetic application wide table and its data dictionary."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._snapshot_hash: str | None = None

    def _connect(self) -> sqlite3.Connection:
        if not self.db_path.exists():
            raise FileNotFoundError(
                f"Sample database not found: {self.db_path}. "
                "Run scripts/generate_test_wide_table.py first."
            )
        return sqlite3.connect(self.db_path)

    def list_samples(self) -> list[dict[str, Any]]:
        """Return the available local sample."""
        if not self.db_path.exists():
            return []
        return [
            {
                "id": "risk_test_wide",
                "name": "信贷风险测试宽表",
                "path": str(self.db_path),
            }
        ]

    def load_frame(self) -> pd.DataFrame:
        """Load the full wide table."""
        with self._connect() as conn:
            frame = pd.read_sql_query("SELECT * FROM risk_wide_table", conn)
        if "Y" not in frame.columns:
            raise ValueError("risk_wide_table must contain the Y target column")
        return frame

    def info(self) -> dict[str, Any]:
        """Return sample size, date range, splits, and bad rate."""
        with self._connect() as conn:
            row = conn.execute("""
                SELECT count(*) AS rows,
                       sum(Y) AS bad,
                       avg(Y) AS bad_rate,
                       min(application_date) AS start_date,
                       max(application_date) AS end_date
                FROM risk_wide_table
                """).fetchone()
            split_rows = conn.execute("""
                SELECT sample_split, count(*) AS rows, avg(Y) AS bad_rate
                FROM risk_wide_table GROUP BY sample_split ORDER BY sample_split
                """).fetchall()
        return {
            "id": "risk_test_wide",
            "rows": int(row[0] or 0),
            "bad": int(row[1] or 0),
            "bad_rate": float(row[2] or 0),
            "start_date": row[3],
            "end_date": row[4],
            "splits": [
                {"split": item[0], "rows": int(item[1]), "bad_rate": float(item[2])}
                for item in split_rows
            ],
        }

    def fields(self) -> list[dict[str, Any]]:
        """Return the field dictionary used by the editor and agent."""
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT column_name, category, dtype, description, direction,
                       is_pboc, is_risk_feature, time_semantics
                FROM feature_dictionary
                ORDER BY is_risk_feature DESC, category, column_name
                """).fetchall()
        return [
            {
                "name": row[0],
                "category": row[1],
                "dtype": row[2],
                "description": row[3],
                "direction": row[4],
                "is_pboc": bool(row[5]),
                "is_risk_feature": bool(row[6]),
                "time_semantics": row[7],
            }
            for row in rows
        ]

    def snapshot_hash(self) -> str:
        """Return a content hash of the local sample database."""
        if self._snapshot_hash is None:
            self._snapshot_hash = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        return self._snapshot_hash

    def quality_summary(self) -> dict[str, Any]:
        """Return non-PII data-quality counters for the sample."""
        with self._connect() as conn:
            row = conn.execute("""
                SELECT count(*) AS rows,
                       count(DISTINCT customer_id) AS distinct_customers,
                       sum(CASE WHEN Y IS NULL OR Y NOT IN (0, 1) THEN 1 ELSE 0 END) AS unknown_y,
                       sum(CASE WHEN Y = 1 THEN 1 ELSE 0 END) AS bad,
                       sum(CASE WHEN monthly_income IS NULL THEN 1 ELSE 0 END) AS missing_income,
                       sum(CASE WHEN device_age_days IS NULL THEN 1 ELSE 0 END) AS missing_device_age,
                       sum(CASE WHEN pboc_credit_score IS NULL THEN 1 ELSE 0 END) AS missing_pboc_score,
                       min(application_date) AS start_date,
                       max(application_date) AS end_date
                FROM risk_wide_table
                """).fetchone()
            splits = conn.execute("""
                SELECT sample_split, count(*) AS rows, avg(Y) AS bad_rate
                FROM risk_wide_table GROUP BY sample_split ORDER BY sample_split
                """).fetchall()
        return {
            "rows": int(row[0] or 0),
            "distinct_customers": int(row[1] or 0),
            "duplicate_customer_rows": int(row[0] or 0) - int(row[1] or 0),
            "unknown_target": int(row[2] or 0),
            "bad": int(row[3] or 0),
            "bad_rate": float(row[3] or 0) / int(row[0]) if row[0] else 0.0,
            "missing": {
                "monthly_income": int(row[4] or 0),
                "device_age_days": int(row[5] or 0),
                "pboc_credit_score": int(row[6] or 0),
            },
            "start_date": row[7],
            "end_date": row[8],
            "splits": [
                {"split": item[0], "rows": int(item[1]), "bad_rate": float(item[2])}
                for item in splits
            ],
        }
