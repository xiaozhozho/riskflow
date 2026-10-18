"""Dataset upload, parsing, visibility, and metadata application service."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, BinaryIO

from riskflow.adapters.data.ingest_worker import process_dataset
from riskflow.adapters.persistence.audit_store import AuditStore
from riskflow.adapters.persistence.dataset_store import (
    DatasetStore,
    public_dataset,
)
from riskflow.application.access_policy import can_edit, can_view
from riskflow.domain.dataset import detect_dataset_format


class DatasetService:
    """Manage uploaded datasets and their normalized read models."""

    def __init__(
        self,
        store: DatasetStore,
        audit: AuditStore,
        upload_root: str | Path,
    ) -> None:
        self.store = store
        self.audit = audit
        self.upload_root = Path(upload_root)
        self.upload_root.mkdir(parents=True, exist_ok=True)

    def list_datasets(
        self,
        user: dict[str, Any],
        *,
        scope: str = "mine",
        format_name: str | None = None,
        status: str | None = None,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        records = []
        for record in self.store.list_all():
            if not can_view(user, record):
                continue
            if not include_deleted and record["status"] == "deleted":
                continue
            if scope == "mine" and record["owner_user_id"] != user["id"]:
                continue
            if scope == "shared" and (
                record["owner_user_id"] == user["id"] or record["visibility"] != "shared"
            ):
                continue
            if format_name and record["format"] != format_name:
                continue
            if status and record["status"] != status:
                continue
            records.append(public_dataset(record))
        return records

    def upload(
        self,
        *,
        user: dict[str, Any],
        filename: str,
        stream: BinaryIO,
        name: str,
        visibility: str = "private",
        source_name: str = "",
        ip_address: str = "",
    ) -> dict[str, Any]:
        if visibility not in {"private", "shared"}:
            raise ValueError("visibility must be private or shared")
        format_name = detect_dataset_format(filename)
        max_bytes = int(os.getenv("RISKFLOW_MAX_UPLOAD_MB", "512")) * 1024 * 1024
        temp_id = f"data_{os.urandom(6).hex()}"
        directory = self.upload_root / temp_id
        directory.mkdir(parents=True, exist_ok=False)
        suffix = Path(filename).suffix.lower()
        source_path = directory / f"source{suffix}"
        checksum, size = _write_upload(stream, source_path, max_bytes)
        normalized_path = directory / "normalized.sqlite"
        record = self.store.create_processing(
            owner_user_id=user["id"],
            name=name or Path(filename).stem,
            format_name=format_name.value,
            original_filename=Path(filename).name,
            storage_path=str(source_path),
            normalized_path=str(normalized_path),
            checksum_sha256=checksum,
            size_bytes=size,
            visibility=visibility,
            source_name=source_name,
        )
        try:
            result = process_dataset(
                source_path=source_path,
                normalized_path=normalized_path,
                format_name=format_name.value,
                source_name=source_name,
                timeout=float(os.getenv("RISKFLOW_INGEST_TIMEOUT_SECONDS", "120")),
            )
            result["source_name"] = source_name or (
                result.get("available_sources", [""])[0] if result.get("available_sources") else ""
            )
            ready = self.store.mark_ready(record["id"], result)
        except Exception as error:
            self.store.mark_error(record["id"], str(error))
            raise ValueError(str(error)) from error
        self.audit.record(
            actor_user_id=user["id"],
            action="dataset.upload",
            entity_type="dataset",
            entity_id=record["id"],
            details={
                "format": format_name.value,
                "visibility": visibility,
                "size_bytes": size,
            },
            ip_address=ip_address,
        )
        return public_dataset(ready)

    def get(self, user: dict[str, Any], dataset_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        record = self.store.get(dataset_id)
        if record["status"] == "deleted" or not can_view(user, record):
            raise KeyError(f"Unknown dataset: {dataset_id}")
        return record, public_dataset(record)

    def update(
        self,
        *,
        user: dict[str, Any],
        dataset_id: str,
        name: str | None = None,
        visibility: str | None = None,
        source_name: str | None = None,
        ip_address: str = "",
    ) -> dict[str, Any]:
        record = self.store.get(dataset_id)
        if record["status"] == "deleted":
            raise KeyError(f"Unknown dataset: {dataset_id}")
        if not can_edit(user, record):
            raise PermissionError("Dataset is read-only")
        reparse = source_name is not None and source_name != record["source_name"]
        updated = self.store.update_metadata(
            dataset_id,
            name=name,
            visibility=visibility,
            source_name=source_name,
            status="processing" if reparse else None,
        )
        if reparse:
            try:
                result = process_dataset(
                    source_path=updated["storage_path"],
                    normalized_path=updated["normalized_path"],
                    format_name=updated["format"],
                    source_name=source_name,
                    timeout=float(os.getenv("RISKFLOW_INGEST_TIMEOUT_SECONDS", "120")),
                )
                result["source_name"] = source_name
                updated = self.store.mark_ready(dataset_id, result)
            except Exception as error:
                updated = self.store.mark_error(dataset_id, str(error))
                raise ValueError(str(error)) from error
        self.audit.record(
            actor_user_id=user["id"],
            action="dataset.update",
            entity_type="dataset",
            entity_id=dataset_id,
            details={"visibility": visibility, "reparsed": reparse},
            ip_address=ip_address,
        )
        return public_dataset(updated)

    def delete(
        self,
        *,
        user: dict[str, Any],
        dataset_id: str,
        ip_address: str = "",
    ) -> dict[str, Any]:
        record = self.store.get(dataset_id)
        if not can_edit(user, record):
            raise PermissionError("Dataset is read-only")
        deleted = self.store.soft_delete(dataset_id)
        self.audit.record(
            actor_user_id=user["id"],
            action="dataset.delete",
            entity_type="dataset",
            entity_id=dataset_id,
            ip_address=ip_address,
        )
        return public_dataset(deleted)

    def preview(self, user: dict[str, Any], dataset_id: str, limit: int = 20) -> dict[str, Any]:
        self.get(user, dataset_id)
        return {"rows": self.store.preview(dataset_id, limit)}

    def fields(self, user: dict[str, Any], dataset_id: str) -> list[dict[str, Any]]:
        _, record = self.get(user, dataset_id)
        return record["schema"]

    def quality(self, user: dict[str, Any], dataset_id: str) -> dict[str, Any]:
        _, record = self.get(user, dataset_id)
        return record["quality"]

    def ensure_seed(self, admin_user_id: str, sample_service: Any) -> dict[str, Any]:
        """Register the bundled risk_test_wide database as a shared dataset."""
        try:
            return public_dataset(self.store.get("risk_test_wide"))
        except KeyError:
            pass
        sample_path = Path(sample_service.db_path)
        fields = sample_service.fields()
        profile = sample_service.info()
        quality = sample_service.quality_summary()
        record = self.store.create_processing(
            owner_user_id=admin_user_id,
            name="信贷风险测试宽表",
            format_name="sqlite",
            original_filename=sample_path.name,
            storage_path=str(sample_path),
            normalized_path=str(sample_path),
            checksum_sha256=sample_service.snapshot_hash(),
            size_bytes=sample_path.stat().st_size,
            visibility="shared",
            source_name="risk_wide_table",
            dataset_id="risk_test_wide",
        )
        return public_dataset(
            self.store.mark_ready(
                record["id"],
                {
                    "rows": profile["rows"],
                    "columns": len(fields),
                    "source_name": "risk_wide_table",
                    "available_sources": ["risk_wide_table"],
                    "normalized_table": "risk_wide_table",
                    "fields": fields,
                    "profile": profile,
                    "quality": quality,
                },
            )
        )


def _write_upload(stream: BinaryIO, target: Path, max_bytes: int) -> tuple[str, int]:
    hasher = hashlib.sha256()
    size = 0
    stream.seek(0)
    with target.open("wb") as output:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                output.close()
                target.unlink(missing_ok=True)
                raise ValueError("File exceeds upload limit")
            hasher.update(chunk)
            output.write(chunk)
    return hasher.hexdigest(), size
