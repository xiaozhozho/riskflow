"""Isolated dataset ingestion into a normalized SQLite table."""

from __future__ import annotations

import json
import multiprocessing
import os
import resource
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from riskflow.adapters.data.loaders import (
    build_loader,
    field_dictionary_from_frame,
    normalize_credit_frame,
    quality_summary_from_frame,
)
from riskflow.domain.dataset import default_label_spec


def process_dataset(
    *,
    source_path: str | Path,
    normalized_path: str | Path,
    format_name: str,
    source_name: str = "",
    timeout: float = 120,
    field_mapping: dict[str, str] | None = None,
    label_spec: dict[str, Any] | None = None,
    sensitive_columns: list[str] | None = None,
) -> dict[str, Any]:
    """Parse a file in a child process and atomically materialize normalized data."""
    source = Path(source_path)
    normalized = Path(normalized_path)
    if not source.exists():
        raise ValueError("Dataset source file does not exist")
    normalized.parent.mkdir(parents=True, exist_ok=True)
    normalized.unlink(missing_ok=True)
    result_path = normalized.parent / f".ingest-{uuid.uuid4().hex}.json"
    result_path.unlink(missing_ok=True)

    context = multiprocessing.get_context("spawn")
    process = context.Process(
        target=_ingest_main,
        args=(
            str(source),
            str(normalized),
            str(result_path),
            format_name,
            source_name,
            field_mapping or {},
            label_spec or default_label_spec(),
            sensitive_columns or [],
        ),
    )
    process.start()
    process.join(timeout)
    if process.is_alive():
        process.terminate()
        process.join(5)
        normalized.unlink(missing_ok=True)
        result_path.unlink(missing_ok=True)
        raise ValueError("Dataset parsing timed out")

    payload: dict[str, Any] | None = None
    if result_path.exists():
        try:
            payload = json.loads(result_path.read_text(encoding="utf-8"))
        finally:
            result_path.unlink(missing_ok=True)
    if process.exitcode != 0 or not payload or not payload.get("ok"):
        normalized.unlink(missing_ok=True)
        message = (payload or {}).get("error") or "Dataset parsing failed"
        raise ValueError(message)
    return payload["result"]


def _ingest_main(
    source_path: str,
    normalized_path: str,
    result_path: str,
    format_name: str,
    source_name: str,
    field_mapping: dict[str, str],
    label_spec: dict[str, Any],
    sensitive_columns: list[str],
) -> None:
    _apply_resource_limits()
    output = Path(normalized_path)
    result_file = Path(result_path)
    try:
        loader = build_loader(format_name)
        available_sources = loader.discover_sources(Path(source_path))
        frame = loader.load(Path(source_path), source_name)
        normalized, profile = normalize_credit_frame(frame, field_mapping)
        with sqlite3.connect(output) as conn:
            normalized.to_sql(
                "dataset_data",
                conn,
                if_exists="replace",
                index=False,
                chunksize=5000,
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_dataset_customer_id " "ON dataset_data(customer_id)"
            )
        fields = field_dictionary_from_frame(normalized)
        quality = quality_summary_from_frame(normalized)
        payload = {
            "ok": True,
            "result": {
                "rows": int(len(normalized)),
                "columns": int(len(normalized.columns)),
                "profile": profile,
                "quality": quality,
                "fields": fields,
                "available_sources": available_sources,
                "normalized_table": "dataset_data",
                "field_mapping": field_mapping,
                "label_spec": label_spec,
                "sensitive_columns": sensitive_columns,
                "auto_generated": profile.get("auto_generated", []),
            },
        }
        _write_json(result_file, payload)
    except Exception as error:  # pragma: no cover - subprocess boundary
        output.unlink(missing_ok=True)
        message = f"{type(error).__name__}: {error}".replace(source_path, "upload")
        _write_json(result_file, {"ok": False, "error": message})
        raise


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    temporary.replace(path)


def _apply_resource_limits() -> None:
    cpu = int(os.getenv("RISKFLOW_INGEST_CPU_SECONDS", "120"))
    for limit_name, value in (
        ("RLIMIT_CPU", cpu),
        ("RLIMIT_FSIZE", 2 * 1024 * 1024 * 1024),
    ):
        limit = getattr(resource, limit_name, None)
        if limit is None:
            continue
        try:
            resource.setrlimit(limit, (value, value))
        except (OSError, ValueError):
            continue
