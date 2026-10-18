"""Advanced strategy analytics built on row-level backtest decisions."""

from __future__ import annotations

from typing import Any

import pandas as pd

from riskflow.adapters.persistence.strategy_store import StrategyStore
from riskflow.application.access_policy import can_view
from riskflow.application.dataset_registry import DatasetRegistry
from riskflow.core.profit import cutoff_scan
from riskflow.core.univariate import psi_score
from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicySpec
from riskflow.engine.executor import evaluate_policy_with_decisions


class AnalyticsService:
    """Produce segment, stability, manual-capacity, and economic views."""

    def __init__(self, strategies: StrategyStore, datasets: DatasetRegistry) -> None:
        self.strategies = strategies
        self.datasets = datasets

    def analyze(
        self,
        *,
        user: dict[str, Any],
        strategy_id: str,
        version_id: str,
        dataset_id: str,
        split: str = "oot",
        segment_columns: list[str] | None = None,
        score_columns: list[str] | None = None,
        min_sample: int = 30,
        economics: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        strategy = self.strategies.get(strategy_id)
        if strategy["deleted_at"] or not can_view(user, strategy):
            raise KeyError(f"Unknown strategy: {strategy_id}")
        version = self.strategies.get_version(version_id)
        if version["strategy_id"] != strategy_id:
            raise KeyError(f"Unknown strategy version: {version_id}")
        reader = self.datasets.reader_for_user(user, dataset_id)
        frame = reader.load_frame()
        policy = PolicySpec.from_dict(version["spec"])
        config = BacktestConfig(split=split, min_sample=min_sample)
        result, decisions = evaluate_policy_with_decisions(
            policy,
            frame,
            config,
            columns=set(frame.columns),
        )
        economic_config = {
            "revenue_per_good": 0.1,
            "lgd": 0.6,
            "ead": 1.0,
            "manual_cost": 0.01,
            **(economics or {}),
        }
        selected_segments = [
            column
            for column in (segment_columns or _default_segment_columns(frame))
            if column in decisions.columns
        ]
        return {
            "strategy": {"id": strategy_id, "name": strategy["name"]},
            "version": {
                "id": version_id,
                "version": version["version"],
                "spec_hash": version["spec_hash"],
                "review_status": version.get("review_status", "draft"),
            },
            "dataset": {
                "id": dataset_id,
                "snapshot_hash": reader.snapshot_hash(),
                "contract_status": reader.metadata.get("contract_status", "confirmed"),
                "auto_generated": reader.metadata.get("auto_generated", []),
            },
            "summary": result.summary,
            "monthly": result.charts.get("monthly", []),
            "segments": {
                column: _segment_rows(decisions, column, economic_config)
                for column in selected_segments
            },
            "psi": _psi_rows(frame, score_columns or []),
            "manual_sensitivity": _manual_sensitivity(policy, frame, config, result),
            "economics": _economics(decisions, economic_config, "separate"),
            "cutoff_curve": _cutoff_rows(frame, score_columns or []),
            "warnings": _warnings(frame, selected_segments, result.charts.get("monthly", [])),
        }


def _default_segment_columns(frame: pd.DataFrame) -> list[str]:
    candidates = []
    for column in frame.select_dtypes(include=["object", "category", "bool"]).columns:
        if column in {"customer_id", "application_id"}:
            continue
        unique = frame[column].nunique(dropna=True)
        if 2 <= unique <= 20:
            candidates.append(str(column))
        if len(candidates) >= 2:
            break
    return candidates


def _segment_rows(
    decisions: pd.DataFrame,
    column: str,
    economics: dict[str, float],
) -> list[dict[str, Any]]:
    work = decisions[[column, "_decision", "_target"]].copy()
    work[column] = work[column].fillna("UNKNOWN").astype(str)
    total_bad = max(1, int(work["_target"].sum()))
    rows = []
    for value, group in work.groupby(column, observed=True):
        accepted = _accepted(group["_decision"], "separate")
        intercepted = _intercepted(group["_decision"], "separate")
        bad = int(group["_target"].sum())
        accepted_bad = int(group.loc[accepted, "_target"].sum())
        accepted_good = int(accepted.sum()) - accepted_bad
        rows.append(
            {
                "segment": value,
                "total": int(len(group)),
                "approval_rate": float(accepted.mean()) if len(group) else 0.0,
                "bad_rate": bad / len(group) if len(group) else 0.0,
                "bad_capture": int(group.loc[intercepted, "_target"].sum()) / total_bad,
                "manual_rate": float((group["_decision"] == "manual").mean()),
                "expected_profit": {
                    **economics,
                    "approved_good": accepted_good,
                    "approved_bad": accepted_bad,
                },
            }
        )
    for row in rows:
        row["expected_profit"] = _profit(
            row["expected_profit"]["approved_good"],
            row["expected_profit"]["approved_bad"],
            int(round(row["manual_rate"] * row["total"])),
            economics,
        )
    return sorted(rows, key=lambda item: item["total"], reverse=True)[:20]


def _manual_sensitivity(
    policy: PolicySpec,
    frame: pd.DataFrame,
    config: BacktestConfig,
    base_result: Any,
) -> dict[str, Any]:
    result = {"separate": base_result.summary}
    for resolution in ("approve", "reject"):
        result[resolution] = evaluate_policy_with_decisions(
            policy,
            frame,
            BacktestConfig(
                split=config.split,
                manual_resolution=resolution,
                target=config.target,
                key=config.key,
                min_sample=config.min_sample,
            ),
            columns=set(frame.columns),
        )[0].summary
    return result


def _psi_rows(frame: pd.DataFrame, score_columns: list[str]) -> list[dict[str, Any]]:
    if "sample_split" not in frame.columns:
        return []
    train = frame["sample_split"].astype(str).str.lower() == "train"
    oot = frame["sample_split"].astype(str).str.lower() == "oot"
    rows = []
    for column in score_columns:
        if column not in frame.columns or not train.any() or not oot.any():
            continue
        try:
            score = psi_score(frame.loc[train, column], frame.loc[oot, column])
        except ValueError:
            continue
        rows.append(
            {
                "column": column,
                "psi": score,
                "status": "stable" if score < 0.1 else "monitor" if score < 0.25 else "alert",
            }
        )
    return rows


def _economics(
    decisions: pd.DataFrame,
    economics: dict[str, float],
    manual_resolution: str,
) -> dict[str, float]:
    accepted = _accepted(decisions["_decision"], manual_resolution)
    accepted_bad = int(decisions.loc[accepted, "_target"].sum())
    accepted_good = int(accepted.sum()) - accepted_bad
    manual_count = int((decisions["_decision"] == "manual").sum())
    return {
        "approved_good": accepted_good,
        "approved_bad": accepted_bad,
        "manual_count": manual_count,
        "expected_loss": accepted_bad * economics["lgd"] * economics["ead"],
        "expected_revenue": accepted_good * economics["revenue_per_good"],
        "manual_cost": manual_count * economics["manual_cost"],
        "expected_profit": _profit(
            accepted_good,
            accepted_bad,
            manual_count,
            economics,
        ),
    }


def _cutoff_rows(frame: pd.DataFrame, score_columns: list[str]) -> list[dict[str, Any]]:
    if "Y" not in frame.columns:
        return []
    target = pd.to_numeric(frame["Y"], errors="coerce")
    valid = target.isin([0, 1])
    rows = []
    for column in score_columns:
        if column not in frame.columns:
            continue
        scores = pd.to_numeric(frame[column], errors="coerce")
        pair = pd.DataFrame({"y": target, "score": scores})[valid & scores.notna()]
        if len(pair) < 10 or pair["score"].nunique() < 3:
            continue
        thresholds = [
            float(value)
            for value in pair["score"].quantile([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9])
        ]
        curve = cutoff_scan(pair["y"], pair["score"], thresholds)
        for item in curve.to_dict(orient="records"):
            rows.append({"column": column, **item})
    return rows


def _profit(
    approved_good: int,
    approved_bad: int,
    manual_count: int,
    economics: dict[str, float],
) -> float:
    return (
        approved_good * economics["revenue_per_good"]
        - approved_bad * economics["lgd"] * economics["ead"]
        - manual_count * economics["manual_cost"]
    )


def _accepted(decisions: pd.Series, manual_resolution: str) -> pd.Series:
    accepted = decisions.isin(["accept", "pass", "root"])
    if manual_resolution == "approve":
        accepted |= decisions == "manual"
    return accepted


def _intercepted(decisions: pd.Series, manual_resolution: str) -> pd.Series:
    intercepted = decisions.isin(["block"])
    if manual_resolution == "reject":
        intercepted |= decisions == "manual"
    return intercepted


def _warnings(
    frame: pd.DataFrame,
    segment_columns: list[str],
    monthly: list[dict[str, Any]],
) -> list[str]:
    warnings = []
    if "sample_split" not in frame.columns:
        warnings.append("数据缺少 sample_split，无法进行 OOT 稳定性判断")
    if not monthly:
        warnings.append("数据缺少 vintage_month，无法输出月度稳定性")
    if not segment_columns:
        warnings.append("未找到可用分群字段，未生成分群分析")
    return warnings
