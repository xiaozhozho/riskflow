"""Statistical evidence exposed by the deterministic policy engine."""

from __future__ import annotations

import pandas as pd

from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicyNodeType, PolicySpec, RuleNode
from riskflow.engine.executor import evaluate_policy, evaluate_policy_with_decisions


def _sample() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": [f"c{index}" for index in range(100)],
            "sample_split": ["oot"] * 100,
            "application_date": pd.date_range("2024-01-01", periods=100),
            "debt_service_ratio": [0.8] * 20 + [0.2] * 80,
            "Y": [1] * 30 + [0] * 70,
        }
    )


def test_summary_contains_wilson_confidence_intervals() -> None:
    frame = _sample()
    policy = PolicySpec(
        name="confidence",
        version="1.0.0",
        nodes=[
            RuleNode(
                id="reject_high_dti",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="高负债拒绝",
                condition={"field": "debt_service_ratio", "operator": "gt", "value": 0.5},
            )
        ],
    )

    result = evaluate_policy(
        policy,
        frame,
        BacktestConfig(split="oot", min_sample=30),
        columns=set(frame.columns),
    )

    intervals = result.summary["confidence_intervals"]
    assert set(intervals) >= {
        "bad_rate",
        "approval_rate",
        "bad_capture",
        "remaining_bad_rate",
    }
    for interval in intervals.values():
        assert 0.0 <= interval["low"] <= interval["high"] <= 1.0
    assert result.summary["evidence"]["confidence_level"] == 0.95
    assert result.summary["evidence"]["method"] == "wilson"


def test_node_metrics_expose_intervals_and_sample_sufficiency() -> None:
    frame = _sample()
    policy = PolicySpec(
        name="node-confidence",
        version="1.0.0",
        nodes=[
            RuleNode(
                id="small_node",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="小样本规则",
                condition={"field": "debt_service_ratio", "operator": "gt", "value": 0.5},
            )
        ],
    )

    result = evaluate_policy(
        policy,
        frame,
        BacktestConfig(split="oot", min_sample=50),
        columns=set(frame.columns),
    )

    node = result.node_metrics[0]
    assert node["sample_sufficient"] is False
    assert node["confidence_intervals"]["risk"]["low"] <= node["risk"]
    assert node["confidence_intervals"]["bad_capture"]["high"] <= 1.0


def test_row_level_decisions_preserve_summary_counts() -> None:
    frame = _sample()
    policy = PolicySpec(
        name="row-decisions",
        version="1.0.0",
        nodes=[
            RuleNode(
                id="reject_high_dti",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="高负债拒绝",
                condition={"field": "debt_service_ratio", "operator": "gt", "value": 0.5},
            )
        ],
    )

    result, decisions = evaluate_policy_with_decisions(
        policy,
        frame,
        BacktestConfig(split="oot", min_sample=30),
        columns=set(frame.columns),
    )

    assert len(decisions) == result.summary["total"]
    assert int((decisions["_decision"] == "block").sum()) == 20
    assert set(decisions["_rule_id"]) == {"reject_high_dti", "root"}
