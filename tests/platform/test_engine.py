"""Deterministic engine tests for the new policy workbench."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml

from riskflow.application.sample_service import SampleService
from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicyNodeType, PolicySpec, RuleNode
from riskflow.engine.compiler import compile_policy
from riskflow.engine.executor import evaluate_policy, evaluate_policy_with_decisions


def _sample() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": ["c1", "c2", "c3", "c4"],
            "sample_split": ["oot"] * 4,
            "application_date": pd.date_range("2024-01-01", periods=4),
            "debt_service_ratio": [0.1, 0.4, 0.8, 0.2],
            "Y": [0, 1, 1, 0],
        }
    )


def test_compile_and_evaluate_explicit_plan() -> None:
    """A condition, action, and default acceptance form a complete plan."""
    policy = PolicySpec(
        name="test",
        version="1.0",
        nodes=[
            RuleNode(
                id="reject_high",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="高负债拒绝",
                condition={"field": "debt_service_ratio", "operator": "gt", "value": 0.5},
                reason_code="R_DTI",
            )
        ],
    )
    plan = compile_policy(policy, list(_sample().columns))
    assert plan.valid

    result = evaluate_policy(
        policy,
        _sample(),
        BacktestConfig(split="oot", min_sample=1),
        columns=set(_sample().columns),
    )
    assert result.summary["total"] == 4
    assert result.summary["block_rate"] == 0.25
    assert result.node_metrics[0]["matched_total"] == 1
    assert result.decision_counts["root"] == 3
    assert result.tree["children"][0]["node_id"] == "reject_high"


def test_split_and_manual_resolution_are_explicit() -> None:
    """Split filters rows and manual resolution changes remaining risk."""
    frame = _sample()
    policy = PolicySpec(
        name="test",
        version="1.0",
        nodes=[
            RuleNode(
                id="manual",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.MANUAL,
                tag="人工",
                condition={"field": "debt_service_ratio", "operator": "gt", "value": 0.5},
            )
        ],
    )
    separated = evaluate_policy(
        policy,
        frame,
        BacktestConfig(split="oot", manual_resolution="separate"),
        columns=set(frame.columns),
    )
    approved = evaluate_policy(
        policy,
        frame,
        BacktestConfig(split="oot", manual_resolution="approve"),
        columns=set(frame.columns),
    )
    assert separated.summary["remaining_total"] == 3
    assert approved.summary["remaining_total"] == 4


def test_unknown_labels_are_not_counted_as_good() -> None:
    """Unknown labels are excluded and reported instead of inflating good."""
    frame = _sample().copy()
    frame.loc[frame.index[-1], "Y"] = None
    policy = PolicySpec(
        name="test",
        version="1.0",
        nodes=[
            RuleNode(
                id="none",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="none",
                condition={"field": "debt_service_ratio", "operator": "lt", "value": 0},
            )
        ],
    )
    result = evaluate_policy(policy, frame, BacktestConfig(), columns=set(frame.columns))
    assert result.summary["total"] == 3
    assert result.summary["unknown"] == 1
    assert result.summary["bad"] == 2
    assert result.summary["good"] == 1


def test_data_dictionary_has_required_scale() -> None:
    """The generated sample supports the requested feature and PBOC counts."""
    service = SampleService("data/risk_test_wide.db")
    fields = service.fields()
    assert len([item for item in fields if item["is_risk_feature"]]) >= 80
    assert len([item for item in fields if item["is_pboc"]]) >= 50
    assert service.info()["rows"] == 50_000


def test_legacy_yaml_tree_can_be_converted() -> None:
    """Legacy parent/type/expr fields remain readable by the new domain."""
    raw = yaml.safe_load(
        (Path(__file__).parents[2] / "examples" / "review" / "进件V3.yaml").read_text(
            encoding="utf-8"
        )
    )
    policy = PolicySpec.from_dict(raw)
    assert policy.nodes[0].parent_id is None
    assert policy.node_map["2"].parent_id == "1"
    assert policy.node_map["1"].node_type == PolicyNodeType.BLOCK
    assert policy.node_map["1"].expr == "score < 400"


def test_child_subtree_consumption_is_hidden_from_later_root_siblings() -> None:
    """Rows consumed by a nested branch must not re-enter later sibling rules."""
    frame = pd.DataFrame(
        {
            "customer_id": ["r1", "r2", "r3"],
            "sample_split": ["all", "all", "all"],
            "dti": [0.1, 0.8, 0.2],
            "query": [1, 9, 1],
            "score": [500, 720, 680],
            "Y": [1, 1, 0],
        }
    )
    policy = PolicySpec(
        name="nested-tree",
        version="1.0.0",
        nodes=[
            RuleNode(
                id="a",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="A",
                condition={"field": "dti", "operator": "lt", "value": 0.5},
            ),
            RuleNode(
                id="b",
                parent_id="a",
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="B",
                condition={"field": "query", "operator": "gt", "value": 5},
            ),
            RuleNode(
                id="c",
                parent_id=None,
                order=20,
                node_type=PolicyNodeType.ACCEPT,
                tag="C",
                condition={"field": "score", "operator": "ge", "value": 700},
            ),
        ],
    )

    result, decisions = evaluate_policy_with_decisions(
        policy,
        frame,
        BacktestConfig(split="all", min_sample=1),
        columns=set(frame.columns),
    )

    final = decisions.set_index("customer_id")[["_decision", "_rule_id"]].to_dict("index")
    assert final["r1"] == {"_decision": "block", "_rule_id": "a"}
    assert final["r2"] == {"_decision": "block", "_rule_id": "b"}
    assert final["r3"] == {"_decision": "block", "_rule_id": "a"}
    assert result.summary["block_rate"] == 1.0
    assert result.summary["approval_rate"] == 0.0
    node_b = next(item for item in result.node_metrics if item["node_id"] == "b")
    assert node_b["scope_total"] == 1
    assert node_b["matched_total"] == 1


def test_accept_is_leaf_only() -> None:
    """ACCEPT is a terminal decision and cannot own child nodes."""
    frame = pd.DataFrame(
        {
            "customer_id": ["r1"],
            "sample_split": ["all"],
            "query": [9],
            "Y": [1],
        }
    )
    policy = PolicySpec(
        name="accept-leaf",
        version="1.0.0",
        nodes=[
            RuleNode(
                id="accept",
                parent_id=None,
                order=10,
                node_type=PolicyNodeType.ACCEPT,
                tag="ACCEPT",
                condition={"field": "query", "operator": "gt", "value": 5},
            ),
            RuleNode(
                id="child",
                parent_id="accept",
                order=10,
                node_type=PolicyNodeType.BLOCK,
                tag="child",
                condition={"field": "query", "operator": "gt", "value": 5},
            ),
        ],
    )
    plan = compile_policy(policy, list(frame.columns))
    assert plan.valid is False
    assert any(issue.code == "LEAF_NODE_HAS_CHILDREN" for issue in plan.issues)
