"""Persisted residual funnel links for policy execution."""

from __future__ import annotations

import pandas as pd

from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicySpec
from riskflow.engine.executor import evaluate_policy_with_decisions


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": ["minor", "adult", "senior"],
            "sample_split": ["all"] * 3,
            "age": [17, 30, 60],
            "score": [10, 10, 10],
            "Y": [1, 0, 1],
        }
    )


def _policy() -> dict:
    return {
        "name": "funnel",
        "version": "1.0.0",
        "nodes": [
            {
                "id": "under_18",
                "parent_id": None,
                "order": 10,
                "node_type": "branch",
                "tag": "18岁以下",
                "condition": {"field": "age", "operator": "lt", "value": 18},
            },
            {
                "id": "minor_block",
                "parent_id": "under_18",
                "order": 10,
                "node_type": "block",
                "tag": "未成年阻断",
                "condition": {"field": "score", "operator": "ge", "value": 0},
            },
            {
                "id": "adult",
                "parent_id": None,
                "order": 20,
                "node_type": "branch",
                "tag": "18至50岁",
                "condition": {"field": "age", "operator": "lt", "value": 50},
            },
            {
                "id": "adult_accept",
                "parent_id": "adult",
                "order": 10,
                "node_type": "accept",
                "tag": "中青年通过",
                "condition": {"field": "score", "operator": "ge", "value": 0},
            },
            {
                "id": "senior_block",
                "parent_id": None,
                "order": 30,
                "node_type": "block",
                "tag": "高龄阻断",
                "condition": {"field": "score", "operator": "ge", "value": 0},
            },
        ],
    }


def test_policy_normalizes_siblings_into_next_id_funnel() -> None:
    """Same-scope order is materialized as an explicit residual chain."""
    policy = PolicySpec.from_dict(_policy())
    nodes = policy.node_map

    assert nodes["under_18"].next_id == "adult"
    assert nodes["adult"].next_id == "senior_block"
    assert nodes["senior_block"].next_id is None
    assert nodes["minor_block"].next_id is None
    assert nodes["adult_accept"].next_id is None


def test_branch_routes_matched_rows_and_unmatched_rows_follow_next_id() -> None:
    """Branches are pass-through routing nodes, not rejection decisions."""
    frame = _frame()
    result, decisions = evaluate_policy_with_decisions(
        _policy(),
        frame,
        BacktestConfig(split="all", min_sample=1),
        columns=set(frame.columns),
    )

    final = decisions.set_index("customer_id")[["_decision", "_rule_id"]].to_dict("index")
    assert final["minor"] == {"_decision": "block", "_rule_id": "minor_block"}
    assert final["adult"] == {"_decision": "accept", "_rule_id": "adult_accept"}
    assert final["senior"] == {"_decision": "block", "_rule_id": "senior_block"}
    assert "branch" not in result.decision_counts

    metrics = {item["node_id"]: item for item in result.node_metrics}
    assert metrics["under_18"]["scope_total"] == 3
    assert metrics["under_18"]["matched_total"] == 1
    assert metrics["under_18"]["remaining_total"] == 2
    assert metrics["adult"]["scope_total"] == 2
    assert metrics["adult"]["matched_total"] == 1
    assert metrics["adult"]["remaining_total"] == 1
    assert metrics["senior_block"]["scope_total"] == 1
    assert metrics["senior_block"]["matched_total"] == 1
    assert metrics["senior_block"]["remaining_total"] == 0
