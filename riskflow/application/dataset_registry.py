"""Resolve managed datasets for authorized backtest execution."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from riskflow.adapters.data.dataset_reader import ManagedDatasetReader
from riskflow.adapters.persistence.dataset_store import DatasetStore
from riskflow.application.access_policy import can_view


class DatasetRegistry:
    """Lookup normalized dataset readers."""

    def __init__(self, store: DatasetStore) -> None:
        self.store = store

    def reader_for_execution(self, dataset_id: str) -> ManagedDatasetReader:
        record = self.store.get(dataset_id)
        if record["status"] != "ready" or record["deleted_at"]:
            raise KeyError(f"Dataset is not available: {dataset_id}")
        _require_confirmed_contract(record)
        return ManagedDatasetReader(
            normalized_path=Path(record["normalized_path"]),
            metadata=record,
        )

    def reader_for_user(
        self,
        user: dict[str, Any],
        dataset_id: str,
    ) -> ManagedDatasetReader:
        record = self.store.get(dataset_id)
        if record["status"] != "ready" or record["deleted_at"] or not can_view(user, record):
            raise KeyError(f"Dataset is not available: {dataset_id}")
        _require_confirmed_contract(record)
        return ManagedDatasetReader(
            normalized_path=Path(record["normalized_path"]),
            metadata=record,
        )


def _require_confirmed_contract(record: dict[str, Any]) -> None:
    if record.get("contract_status", "confirmed") != "confirmed":
        raise ValueError("数据集口径尚未确认，请先确认数据合同后再回测")
