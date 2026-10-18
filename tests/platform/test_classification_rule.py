"""Classification nodes route samples into differentiated child branches."""

from __future__ import annotations

import pandas as pd

from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicyNodeType, PolicySpec, RuleNode
from riskflow.engine.executor import evaluate_policy_with_decisions


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": ["under_18", "mid_1", "mid_2", "senior"],
            "sample_split": ["all"] * 4,
            "age": [17, 30, 42, 60],
            "score": [10, 10, 10, 10],
            "Y": [1, 0, 1, 1],
        }
    )


def _split_policy() -> PolicySpec:
    return PolicySpec(
        name="age-segments",
        version="1.0.0",
        nodes=[
            RuleNode(
                id="under_18",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.BRANCH,
                tag="18岁以下",
                condition={"field": "age", "operator": "lt", "value": 18},
            ),
            RuleNode(
                id="mid_age",
                parent_id=None,
                order=20,
                node_type=PolicyNodeType.BRANCH,
                tag="18至50岁",
                condition={
                    "all": [
                        {"field": "age", "operator": "ge", "value": 18},
                        {"field": "age", "operator": "lt", "value": 50},
                    ]
                },
            ),
            RuleNode(
                id="senior",
                parent_id=None,
                order=30,
                node_type=PolicyNodeType.BRANCH,
                tag="50岁及以上",
                condition={"field": "age", "operator": "ge", "value": 50},
            ),
            RuleNode(
                id="under_18_reject",
                parent_id="under_18",
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="未成年人拒绝",
                condition={"field": "score", "operator": "ge", "value": 0},
            ),
            RuleNode(
                id="mid_accept",
                parent_id="mid_age",
                order=10,
                node_type=PolicyNodeType.ACCEPT,
                tag="中青年通过",
                condition={"field": "score", "operator": "ge", "value": 0},
            ),
            RuleNode(
                id="senior_reject",
                parent_id="senior",
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="高龄拒绝",
                condition={"field": "score", "operator": "ge", "value": 0},
            ),
            RuleNode(
                id="fallback",
                parent_id=None,
                order=40,
                node_type=PolicyNodeType.BLOCK,
                tag="兜底",
                condition={"field": "score", "operator": "ge", "value": 0},
            ),
        ],
    )


def test_split_routes_each_segment_to_its_own_branch() -> None:
    frame = _frame()
    result, decisions = evaluate_policy_with_decisions(
        _split_policy(),
        frame,
        BacktestConfig(split="all", min_sample=1),
        columns=set(frame.columns),
    )

    final = decisions.set_index("customer_id")[["_decision", "_rule_id"]].to_dict("index")
    assert final["under_18"] == {"_decision": "block", "_rule_id": "under_18_reject"}
    assert final["mid_1"] == {"_decision": "accept", "_rule_id": "mid_accept"}
    assert final["mid_2"] == {"_decision": "accept", "_rule_id": "mid_accept"}
    assert final["senior"] == {"_decision": "block", "_rule_id": "senior_reject"}
    assert result.summary["approval_rate"] == 0.5

    metrics = {item["node_id"]: item for item in result.node_metrics}
    assert metrics["under_18"]["matched_total"] == 1
    assert metrics["mid_age"]["matched_total"] == 2
    assert metrics["senior"]["matched_total"] == 1
    assert metrics["fallback"]["matched_total"] == 0


def test_split_children_are_rendered_as_a_branch_tree() -> None:
    result, _ = evaluate_policy_with_decisions(
        _split_policy(),
        _frame(),
        BacktestConfig(split="all", min_sample=1),
        columns={"customer_id", "sample_split", "age", "score", "Y"},
    )
    branches = result.tree["children"]
    assert [child["node_id"] for child in branches] == [
        "under_18",
        "mid_age",
        "senior",
        "fallback",
    ]
