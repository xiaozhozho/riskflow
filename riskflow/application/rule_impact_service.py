"""Estimate the business impact of a reusable rule before insertion."""

from __future__ import annotations

from typing import Any

from riskflow.adapters.persistence.rule_store import RuleStore
from riskflow.application.access_policy import can_view
from riskflow.application.dataset_registry import DatasetRegistry
from riskflow.application.store import AppStore
from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicyNodeType, PolicySpec, RuleNode
from riskflow.engine.executor import evaluate_policy, evaluate_policy_with_decisions


class RuleImpactService:
    """Preview one rule against a dataset and the current policy draft."""

    def __init__(
        self,
        rules: RuleStore,
        drafts: AppStore,
        datasets: DatasetRegistry,
    ) -> None:
        self.rules = rules
        self.drafts = drafts
        self.datasets = datasets

    def analyze(
        self,
        *,
        user: dict[str, Any],
        rule_id: str,
        dataset_id: str,
        split: str = "oot",
        min_sample: int = 30,
        draft_id: str | None = None,
    ) -> dict[str, Any]:
        rule = self.rules.get(rule_id)
        if rule["deleted_at"] or not can_view(user, rule):
            raise KeyError(f"Unknown rule: {rule_id}")
        reader = self.datasets.reader_for_user(user, dataset_id)
        frame = reader.load_frame()
        policy = PolicySpec(
            name=f"规则影响预览:{rule['name']}",
            version="0.0.0",
            min_sample=min_sample,
            nodes=[
                RuleNode(
                    id="impact_rule",
                    parent_id=None,
                    order=10,
                    node_type=PolicyNodeType(rule["node_type"]),
                    tag=rule["name"],
                    condition=rule["condition"],
                    expr=rule["expr"],
                    reason_code=rule["reason_code"],
                )
            ],
        )
        config = BacktestConfig(split=split, min_sample=min_sample)
        result = evaluate_policy(policy, frame, config, columns=set(frame.columns))
        metric = result.node_metrics[0]
        payload = {
            "rule_id": rule_id,
            "rule_name": rule["name"],
            "dataset_id": dataset_id,
            "split": split,
            "matched_total": metric["matched_total"],
            "matched_rate": metric["matched_rate"],
            "bad": metric["bad"],
            "risk": metric["risk"],
            "lift": metric["lift"],
            "bad_capture": metric["bad_capture"],
            "sample_sufficient": metric["sample_sufficient"],
            "confidence_intervals": metric["confidence_intervals"],
            "draft_overlap": None,
        }
        if draft_id:
            draft = self.drafts.get_draft(draft_id)
            if user["role"] != "admin" and draft.owner_user_id != user["id"]:
                raise PermissionError("Policy draft is read-only")
            _, rule_decisions = evaluate_policy_with_decisions(
                policy,
                frame,
                config,
                columns=set(frame.columns),
            )
            _, draft_decisions = evaluate_policy_with_decisions(
                draft.spec,
                frame,
                config,
                columns=set(frame.columns),
            )
            matched = rule_decisions["_rule_id"] == "impact_rule"
            existing_intercept = draft_decisions["_decision"].isin({"block", "manual"})
            overlap = matched & existing_intercept
            payload["draft_overlap"] = {
                "draft_id": draft_id,
                "overlap_count": int(overlap.sum()),
                "overlap_rate": (
                    float(overlap.sum()) / int(matched.sum()) if int(matched.sum()) else 0.0
                ),
                "overlap_bad": int(rule_decisions.loc[overlap, "_target"].sum()),
            }
        return payload
