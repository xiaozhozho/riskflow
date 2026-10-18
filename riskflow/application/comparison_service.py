"""Side-by-side comparison of immutable strategy versions."""

from __future__ import annotations

from typing import Any

from riskflow.adapters.persistence.strategy_store import StrategyStore
from riskflow.application.access_policy import can_view
from riskflow.application.dataset_registry import DatasetRegistry
from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicySpec
from riskflow.engine.executor import evaluate_policy

COMPARISON_METRICS = (
    "approval_rate",
    "block_rate",
    "manual_rate",
    "bad_rate",
    "bad_capture",
    "remaining_bad_rate",
    "risk_reduction",
)


class ComparisonService:
    """Evaluate two versions on the same dataset and explain their differences."""

    def __init__(self, strategies: StrategyStore, datasets: DatasetRegistry) -> None:
        self.strategies = strategies
        self.datasets = datasets

    def compare(
        self,
        *,
        user: dict[str, Any],
        strategy_id: str,
        base_version_id: str,
        candidate_version_id: str,
        dataset_id: str,
        split: str = "oot",
        manual_resolution: str = "separate",
        min_sample: int = 30,
    ) -> dict[str, Any]:
        strategy = self.strategies.get(strategy_id)
        if strategy["deleted_at"] or not can_view(user, strategy):
            raise KeyError(f"Unknown strategy: {strategy_id}")
        base = self.strategies.get_version(base_version_id)
        candidate = self.strategies.get_version(candidate_version_id)
        if base["strategy_id"] != strategy_id or candidate["strategy_id"] != strategy_id:
            raise KeyError("Both versions must belong to the selected strategy")

        reader = self.datasets.reader_for_user(user, dataset_id)
        frame = reader.load_frame()
        columns = set(frame.columns)
        config = BacktestConfig(
            split=split,
            manual_resolution=manual_resolution,
            min_sample=min_sample,
        )
        base_result = evaluate_policy(
            PolicySpec.from_dict(base["spec"]),
            frame,
            config,
            columns=columns,
        )
        candidate_result = evaluate_policy(
            PolicySpec.from_dict(candidate["spec"]),
            frame,
            config,
            columns=columns,
        )
        base_metrics = _selected_metrics(base_result.summary)
        candidate_metrics = _selected_metrics(candidate_result.summary)
        delta = {
            metric: candidate_metrics[metric] - base_metrics[metric]
            for metric in COMPARISON_METRICS
        }
        decision_actions = set(base_result.decision_counts) | set(candidate_result.decision_counts)
        decision_shift = {
            "base": base_result.decision_counts,
            "candidate": candidate_result.decision_counts,
            "candidate_minus_base": {
                action: candidate_result.decision_counts.get(action, 0)
                - base_result.decision_counts.get(action, 0)
                for action in sorted(decision_actions)
            },
        }
        return {
            "strategy": {"id": strategy_id, "name": strategy["name"]},
            "base_version": _version_ref(base),
            "candidate_version": _version_ref(candidate),
            "dataset": {
                "id": dataset_id,
                "snapshot_hash": reader.snapshot_hash(),
            },
            "config": config.to_dict(),
            "metrics": {
                "base": base_metrics,
                "candidate": candidate_metrics,
                "delta": delta,
            },
            "rule_diff": _rule_diff(base["spec"], candidate["spec"]),
            "decision_shift": decision_shift,
            "base_summary": base_result.summary,
            "candidate_summary": candidate_result.summary,
        }


def _selected_metrics(summary: dict[str, Any]) -> dict[str, float]:
    return {metric: float(summary.get(metric, 0.0)) for metric in COMPARISON_METRICS}


def _version_ref(version: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": version["id"],
        "version": version["version"],
        "spec_hash": version["spec_hash"],
        "created_at": version["created_at"],
        "review_status": version.get("review_status", "draft"),
    }


def _rule_diff(base_spec: dict[str, Any], candidate_spec: dict[str, Any]) -> dict[str, Any]:
    base_nodes = {str(node["id"]): node for node in base_spec.get("nodes", [])}
    candidate_nodes = {str(node["id"]): node for node in candidate_spec.get("nodes", [])}
    added = [
        {"node_id": node_id, "node": candidate_nodes[node_id]}
        for node_id in sorted(candidate_nodes.keys() - base_nodes.keys())
    ]
    removed = [
        {"node_id": node_id, "node": base_nodes[node_id]}
        for node_id in sorted(base_nodes.keys() - candidate_nodes.keys())
    ]
    changed = []
    unchanged = 0
    compare_fields = (
        "parent_id",
        "order",
        "node_type",
        "tag",
        "condition",
        "expr",
        "reason_code",
    )
    for node_id in sorted(base_nodes.keys() & candidate_nodes.keys()):
        before = base_nodes[node_id]
        after = candidate_nodes[node_id]
        fields = {
            field: {"base": before.get(field), "candidate": after.get(field)}
            for field in compare_fields
            if before.get(field) != after.get(field)
        }
        if fields:
            changed.append({"node_id": node_id, "fields": fields})
        else:
            unchanged += 1
    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchanged": unchanged,
    }
