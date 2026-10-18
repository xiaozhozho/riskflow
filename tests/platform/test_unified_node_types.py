"""Unified policy node types and classification branch routing."""

from __future__ import annotations

import pandas as pd

from riskflow.agent.parser import parse_add_rule
from riskflow.application.store import AppStore
from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicySpec
from riskflow.engine.compiler import compile_policy
from riskflow.engine.executor import evaluate_policy_with_decisions


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": ["minor", "adult_1", "adult_2", "senior"],
            "sample_split": ["all"] * 4,
            "age": [17, 30, 42, 60],
            "score": [10, 10, 10, 10],
            "Y": [1, 0, 1, 0],
        }
    )


def _unified_policy() -> dict:
    return {
        "name": "unified-age-policy",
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
                "tag": "未成年人阻断",
                "condition": {"field": "score", "operator": "ge", "value": 0},
            },
            {
                "id": "adult",
                "parent_id": None,
                "order": 20,
                "node_type": "branch",
                "tag": "18至50岁",
                "condition": {
                    "all": [
                        {"field": "age", "operator": "ge", "value": 18},
                        {"field": "age", "operator": "lt", "value": 50},
                    ]
                },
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
                "id": "senior_fallback",
                "parent_id": None,
                "order": 30,
                "node_type": "manual",
                "tag": "高龄转人工",
                "condition": {"field": "age", "operator": "ge", "value": 50},
            },
        ],
    }


def test_legacy_policy_is_normalized_to_unified_node_types() -> None:
    """Legacy reject/pass/split nodes become block/branch under one node type."""
    policy = PolicySpec.from_dict(
        {
            "name": "legacy",
            "version": "1.0.0",
            "nodes": [
                {
                    "id": "age_split",
                    "parent_id": None,
                    "order": 10,
                    "action": "pass",
                    "node_type": "split",
                    "tag": "年龄分类",
                },
                {
                    "id": "young",
                    "parent_id": "age_split",
                    "order": 10,
                    "action": "pass",
                    "node_type": "branch",
                    "tag": "18岁以下",
                    "condition": {"field": "age", "operator": "lt", "value": 18},
                },
                {
                    "id": "young_block",
                    "parent_id": "young",
                    "order": 10,
                    "action": "reject",
                    "node_type": "rule",
                    "tag": "未成年人拒绝",
                    "condition": {"field": "score", "operator": "ge", "value": 0},
                },
                {
                    "id": "evidence",
                    "parent_id": None,
                    "order": 20,
                    "action": "pass",
                    "node_type": "rule",
                    "tag": "仅记录命中",
                    "condition": {"field": "score", "operator": "gt", "value": 5},
                },
            ],
        }
    )

    nodes = policy.node_map
    assert "age_split" not in nodes
    assert nodes["young"].parent_id is None
    assert nodes["young"].node_type.value == "branch"
    assert nodes["young_block"].node_type.value == "block"
    assert nodes["young_block"].parent_id == "young"
    assert nodes["evidence"].node_type.value == "branch"
    assert all("action" not in node for node in policy.to_dict()["nodes"])


def test_branch_routes_only_matched_rows_into_its_subtree() -> None:
    """A branch consumes its matched cohort like accept but may own child rules."""
    frame = _frame()
    result, decisions = evaluate_policy_with_decisions(
        _unified_policy(),
        frame,
        BacktestConfig(split="all", min_sample=1),
        columns=set(frame.columns),
    )

    final = decisions.set_index("customer_id")[["_decision", "_rule_id"]].to_dict("index")
    assert final["minor"] == {"_decision": "block", "_rule_id": "minor_block"}
    assert final["adult_1"] == {"_decision": "accept", "_rule_id": "adult_accept"}
    assert final["adult_2"] == {"_decision": "accept", "_rule_id": "adult_accept"}
    assert final["senior"] == {"_decision": "manual", "_rule_id": "senior_fallback"}
    assert set(result.decision_counts) == {"accept", "block", "manual"}

    metrics = {item["node_id"]: item for item in result.node_metrics}
    assert metrics["under_18"]["matched_total"] == 1
    assert metrics["adult"]["matched_total"] == 2
    assert metrics["minor_block"]["matched_total"] == 1
    assert metrics["adult_accept"]["matched_total"] == 2
    assert metrics["under_18"]["node_type"] == "branch"
    assert result.summary["block_rate"] == 0.25


def test_accept_must_be_leaf_while_branch_can_own_children() -> None:
    """Accept is leaf-only; branch is explicitly a non-terminal routing node."""
    accept_with_child = {
        "name": "invalid-accept",
        "version": "1.0.0",
        "nodes": [
            {
                "id": "accept",
                "parent_id": None,
                "order": 10,
                "node_type": "accept",
                "tag": "通过",
                "condition": {"field": "score", "operator": "ge", "value": 0},
            },
            {
                "id": "child",
                "parent_id": "accept",
                "order": 10,
                "node_type": "block",
                "tag": "子规则",
                "condition": {"field": "age", "operator": "lt", "value": 18},
            },
        ],
    }
    plan = compile_policy(accept_with_child, {"score", "age"})
    assert not plan.valid
    assert any(issue.code == "LEAF_NODE_HAS_CHILDREN" for issue in plan.issues)

    valid_branch = compile_policy(_unified_policy(), {"score", "age"})
    assert valid_branch.valid


def test_agent_emits_unified_node_type() -> None:
    """Natural-language rejection creates a block node, never a reject action."""
    operation = parse_add_rule(
        "新增规则：贷记卡使用率高于 0.8，拒绝",
        {"credit_card_utilization": "REAL"},
        [],
    )

    assert operation is not None
    assert operation["node"]["node_type"] == "block"
    assert "action" not in operation["node"]


def test_legacy_backtest_result_is_merged_when_loaded(tmp_path) -> None:
    """Historical reject/block results read back as one block decision."""
    store = AppStore(tmp_path / "app.db")
    draft = store.get_draft("draft_baseline")
    run = store.create_run(
        draft_id=draft.id,
        revision=draft.revision,
        spec=draft.spec.to_dict(),
        sample_id="sample",
        config={},
    )
    store.update_run(
        run["id"],
        result={
            "summary": {"reject_rate": 0.6, "block_rate": 0.1},
            "decision_counts": {"reject": 3, "block": 1, "accept": 2},
            "node_metrics": [
                {"node_id": "old", "tag": "旧拒绝", "action": "reject"},
            ],
            "charts": {
                "decisions": [
                    {"action": "reject", "count": 3, "rate": 0.3},
                    {"action": "block", "count": 1, "rate": 0.1},
                ],
                "nodes": [{"node_id": "old", "tag": "旧拒绝", "action": "reject"}],
            },
            "tree": {
                "node_id": "root",
                "action": "accept",
                "children": [{"node_id": "old", "action": "reject", "children": []}],
            },
            "policy": {
                "name": "legacy",
                "version": "1.0.0",
                "nodes": [
                    {
                        "id": "old",
                        "parent_id": None,
                        "order": 10,
                        "action": "reject",
                        "node_type": "rule",
                        "tag": "旧拒绝",
                        "condition": {"field": "score", "operator": "lt", "value": 600},
                    }
                ],
            },
        },
    )

    loaded = store.get_run(run["id"])["result"]
    assert loaded["summary"]["block_rate"] == 0.7
    assert loaded["decision_counts"]["block"] == 4
    assert loaded["charts"]["decisions"] == [{"action": "block", "count": 4, "rate": 0.4}]
    assert loaded["node_metrics"][0]["node_type"] == "block"
    assert loaded["charts"]["nodes"][0]["node_type"] == "block"
    assert loaded["tree"]["children"][0]["node_type"] == "block"
    assert loaded["policy"]["nodes"][0]["node_type"] == "block"
    assert "action" not in loaded["policy"]["nodes"][0]
