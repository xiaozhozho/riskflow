"""Application orchestration for queued policy backtests."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from riskflow.application.dataset_registry import DatasetRegistry
from riskflow.application.store import AppStore
from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicySpec
from riskflow.engine import ENGINE_VERSION, METRIC_VERSION, evaluate_policy
from riskflow.worker import BacktestWorker


class BacktestService:
    """Create, execute, and read policy backtest runs."""

    def __init__(
        self,
        store: AppStore,
        datasets: Any,
        worker: BacktestWorker,
        strategy_store: Any | None = None,
    ) -> None:
        self.store = store
        self.datasets = datasets
        self.worker = worker
        self.strategy_store = strategy_store

    def submit(
        self,
        draft_id: str,
        revision: int,
        sample_id: str,
        config: dict[str, Any] | None = None,
        *,
        owner_user_id: str | None = None,
        triggered_by_name: str | None = None,
    ) -> dict[str, Any]:
        """Queue a backtest against an exact draft revision."""
        draft = self.store.get_draft(draft_id)
        if draft.revision != revision:
            from riskflow.application.store import RevisionConflict

            raise RevisionConflict(
                f"Draft revision changed: requested {revision}, current {draft.revision}"
            )
        normalized = self._normalize_config(config or {})
        run = self.store.create_run(
            draft_id=draft_id,
            revision=revision,
            spec=draft.spec.to_dict(),
            sample_id=sample_id,
            config=normalized,
            owner_user_id=owner_user_id,
            dataset_id=sample_id,
            triggered_by_name=triggered_by_name,
        )
        self.worker.submit(run["id"], lambda: self.execute(run["id"]))
        return run

    def _normalize_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Validate and normalize API config into stable JSON."""
        split = str(config.get("split", "all"))
        if split not in {"all", "train", "valid", "oot"}:
            raise ValueError("split must be one of all, train, valid, oot")
        manual = str(config.get("manual_resolution", "separate"))
        if manual not in {"separate", "approve", "reject"}:
            raise ValueError("manual_resolution must be separate, approve, or reject")
        return {
            "split": split,
            "manual_resolution": manual,
            "target": "Y",
            "key": "customer_id",
            "min_sample": int(config.get("min_sample", 30)),
        }

    def execute(self, run_id: str) -> None:
        """Execute one run and persist progress and final read model."""
        run = self.store.get_run(run_id)
        try:
            self.store.update_run(run_id, status="RUNNING", progress=10)
            reader = self._reader(run["dataset_id"])
            sample = reader.load_frame()
            self.store.update_run(run_id, progress=35)
            config_data = run["config"]
            config = BacktestConfig(
                split=config_data["split"],
                manual_resolution=config_data["manual_resolution"],
                target=config_data["target"],
                key=config_data["key"],
                min_sample=config_data["min_sample"],
            )
            policy = PolicySpec.from_dict(run["spec"])
            self.store.update_run(run_id, progress=55)
            result = evaluate_policy(
                policy,
                sample,
                config=config,
                columns=set(sample.columns),
            )
            self.store.update_run(run_id, progress=90)
            payload = {
                **result.to_dict(),
                "run_id": run_id,
                "status": "COMPLETED",
                "manifest": {
                    "run_id": run_id,
                    "draft_id": run["draft_id"],
                    "revision": run["revision"],
                    "policy_hash": hashlib.sha256(
                        json.dumps(
                            run["spec"],
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode("utf-8")
                    ).hexdigest(),
                    "sample_id": run["sample_id"],
                    "sample_sha256": reader.snapshot_hash(),
                    "engine_version": ENGINE_VERSION,
                    "metric_version": METRIC_VERSION,
                    "report_schema_version": "1.0",
                    "dataset_contract_status": reader.metadata.get("contract_status", "confirmed"),
                    "dataset_version": int(reader.metadata.get("data_version", 1)),
                    "label_spec": reader.metadata.get("label_spec", {}),
                    "config": run["config"],
                },
                "policy": policy.to_dict(),
                "sample": {
                    **result.sample,
                    "sample_id": run["sample_id"],
                },
            }
            self.store.update_run(
                run_id,
                status="COMPLETED",
                progress=100,
                result=payload,
            )
        except Exception as error:  # pragma: no cover - exercised through API tests
            self.store.update_run(
                run_id,
                status="FAILED",
                progress=100,
                error=f"{type(error).__name__}: {error}",
            )

    def recover_pending(self) -> int:
        """Requeue queued/running jobs after a local process restart."""
        recovered = 0
        for run in self.store.list_runs():
            if run["status"] not in {"QUEUED", "RUNNING"}:
                continue
            self.store.update_run(run["id"], status="QUEUED", progress=0)
            self.worker.submit(run["id"], lambda run_id=run["id"]: self.execute(run_id))
            recovered += 1
        return recovered

    def run_sync(
        self,
        draft_id: str,
        revision: int,
        sample_id: str,
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run synchronously for CLI and unit tests."""
        run = self.submit(draft_id, revision, sample_id, config)
        self.worker.wait(run["id"], timeout=120)
        return self.store.get_run(run["id"])

    def submit_spec(
        self,
        *,
        spec: dict[str, Any],
        source_draft_id: str,
        source_revision: int,
        dataset_id: str,
        owner_user_id: str,
        triggered_by_name: str,
        strategy_version_id: str | None,
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Submit a run for an immutable strategy version or authorized snapshot."""
        normalized = self._normalize_config(config or {})
        run = self.store.create_run(
            draft_id=source_draft_id,
            revision=source_revision,
            spec=spec,
            sample_id=dataset_id,
            config=normalized,
            owner_user_id=owner_user_id,
            strategy_version_id=strategy_version_id,
            dataset_id=dataset_id,
            triggered_by_name=triggered_by_name,
        )
        self.worker.submit(run["id"], lambda: self.execute(run["id"]))
        return run

    def latest_run_for_strategy(self, strategy_id: str) -> dict[str, Any] | None:
        """Return the newest completed run across a strategy's versions."""
        version_ids = [version["id"] for version in self._strategy_versions(strategy_id)]
        for version_id in version_ids:
            runs = self.store.list_runs(strategy_version_id=version_id)
            completed = next((run for run in runs if run["status"] == "COMPLETED"), None)
            if completed:
                return completed
        return None

    def list_strategy_runs(self, strategy_id: str) -> list[dict[str, Any]]:
        """List runs for all immutable versions of a strategy."""
        runs = []
        for version in self._strategy_versions(strategy_id):
            runs.extend(self.store.list_runs(strategy_version_id=version["id"]))
        return sorted(runs, key=lambda item: item["created_at"], reverse=True)

    def _strategy_versions(self, strategy_id: str) -> list[dict[str, Any]]:
        if self.strategy_store is None:
            return []
        return self.strategy_store.list_versions(strategy_id)

    def _reader(self, dataset_id: str) -> Any:
        if isinstance(self.datasets, DatasetRegistry):
            return self.datasets.reader_for_execution(dataset_id)
        return self.datasets
