"""Deterministic engine tests for the new policy workbench."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml

from riskflow.application.sample_service import SampleService
from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicyAction, PolicySpec, RuleNode
from riskflow.engine.compiler import compile_policy
from riskflow.engine.executor import evaluate_policy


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
                action=PolicyAction.REJECT,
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
    assert result.summary["reject_rate"] == 0.25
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
                action=PolicyAction.MANUAL,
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
                action=PolicyAction.REJECT,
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
    assert policy.nodes[2].parent_id == "1"
    assert policy.nodes[0].action.value == "reject"
    assert policy.nodes[0].expr == "score < 400"
