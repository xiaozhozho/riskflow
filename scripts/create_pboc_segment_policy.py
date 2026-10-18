"""Create and backtest the PBOC 550/720 segment demonstration policy."""

from __future__ import annotations

import os
import time
from collections import Counter
from typing import Any

import httpx

from riskflow.domain.policy import PolicySpec

POLICY_NAME = "PBOC_550_720_综合风控策略"
POLICY_VERSION = "1.0.0"


def condition(field: str, operator: str, value: Any | None = None) -> dict[str, Any]:
    """Build one structured condition."""
    clause: dict[str, Any] = {"field": field, "operator": operator}
    if operator not in {"is_null", "not_null"}:
        clause["value"] = value
    return clause


def all_of(*items: dict[str, Any]) -> dict[str, Any]:
    """Combine clauses with logical AND."""
    return {"all": list(items)}


def any_of(*items: dict[str, Any]) -> dict[str, Any]:
    """Combine clauses with logical OR."""
    return {"any": list(items)}


def policy_node(
    node_id: str,
    parent_id: str | None,
    order: int,
    node_type: str,
    tag: str,
    clause: dict[str, Any],
    reason_code: str,
) -> dict[str, Any]:
    """Build one canonical policy node."""
    return {
        "id": node_id,
        "parent_id": parent_id,
        "order": order,
        "node_type": node_type,
        "tag": tag,
        "condition": clause,
        "expr": None,
        "reason_code": reason_code,
        "owner": "策略分析师",
        "note": "PBOC score segments: <550, 550-720, >=720",
    }


def build_nodes() -> list[dict[str, Any]]:
    """Build a 32-node policy with three PBOC score segments."""
    nodes = [
        policy_node(
            "root_pboc_segment",
            None,
            10,
            "branch",
            "根节点｜中征信评分客群路由",
            condition("pboc_credit_score", "not_null"),
            "BR_PBOC_NOT_NULL",
        ),
        policy_node(
            "segment_low",
            "root_pboc_segment",
            10,
            "branch",
            "低分客群｜评分 < 550",
            condition("pboc_credit_score", "lt", 550),
            "BR_PBOC_LOW",
        ),
        policy_node(
            "segment_mid",
            "root_pboc_segment",
            20,
            "branch",
            "中间客群｜550 ≤ 评分 < 720",
            all_of(
                condition("pboc_credit_score", "ge", 550),
                condition("pboc_credit_score", "lt", 720),
            ),
            "BR_PBOC_MID",
        ),
        policy_node(
            "segment_high",
            "root_pboc_segment",
            30,
            "branch",
            "高分客群｜评分 ≥ 720",
            condition("pboc_credit_score", "ge", 720),
            "BR_PBOC_HIGH",
        ),
    ]

    segments = {
        "low": [
            ("pboc_30dpd_count_12m", "ge", 1, "低分-近12月30+逾期拒绝"),
            ("fraud_blacklist_flag", "eq", 1, "低分-反欺诈黑名单拒绝"),
            ("debt_service_ratio", "gt", 0.5, "低分-高负债收入比拒绝"),
            ("pboc_query_count_3m", "ge", 8, "低分-近3月征信查询过多拒绝"),
            ("credit_card_utilization", "ge", 0.9, "低分-贷记卡使用率过高拒绝"),
            ("device_model_risk_score", "ge", 45, "低分-设备风险过高拒绝"),
            ("anti_fraud_rule_hits", "ge", 2, "低分-反欺诈规则多次命中拒绝"),
            ("a_card_score", "lt", 600, "低分-A卡评分偏低拒绝"),
        ],
        "mid": [
            ("pboc_current_overdue_accounts", "ge", 1, "中间-当前存在逾期拒绝"),
            ("pboc_60dpd_count_12m", "ge", 1, "中间-近12月60+逾期拒绝"),
            ("debt_service_ratio", "gt", 0.55, "中间-偿债压力过高拒绝"),
            ("pboc_query_count_3m", "ge", 6, "中间-贷款审批查询过多拒绝"),
            ("credit_card_utilization", "ge", 0.85, "中间-贷记卡额度紧张拒绝"),
            ("fraud_model_score", "ge", 700, "中间-反欺诈模型高风险拒绝"),
            ("device_model_risk_score", "ge", 45, "中间-设备指纹高风险拒绝"),
            ("pboc_public_record_count", "ge", 1, "中间-人行公共记录异常拒绝"),
        ],
        "high": [
            ("fraud_blacklist_flag", "eq", 1, "高分-反欺诈黑名单拒绝"),
            ("pboc_public_record_count", "ge", 1, "高分-人行公共记录异常拒绝"),
            ("debt_service_ratio", "gt", 0.6, "高分-偿债压力严重偏高拒绝"),
            ("pboc_query_count_3m", "ge", 8, "高分-短期资金饥渴拒绝"),
            ("cash_advance_ratio", "ge", 0.08, "高分-现金分期依赖偏高拒绝"),
            ("a_card_score", "lt", 650, "高分-A卡评分偏低拒绝"),
            ("income_stability_score", "lt", 45, "高分-收入稳定性不足拒绝"),
            ("application_velocity_24h", "ge", 4, "高分-异常申请行为拒绝"),
        ],
    }

    for segment, rules in segments.items():
        parent = f"segment_{segment}"
        for index, (field, operator, value, tag) in enumerate(rules, start=1):
            nodes.append(
                policy_node(
                    f"{segment}_{index:02d}_block",
                    parent,
                    index * 10,
                    "block",
                    tag,
                    condition(field, operator, value),
                    f"R_{segment.upper()}_{index:02d}",
                )
            )

    nodes.extend(
        [
            policy_node(
                "low_09_manual",
                "segment_low",
                90,
                "manual",
                "低分-稳定收入客户转人工",
                all_of(
                    condition("income_stability_score", "ge", 75),
                    condition("debt_service_ratio", "le", 0.35),
                ),
                "M_LOW_STABLE_INCOME",
            ),
            policy_node(
                "mid_09_manual",
                "segment_mid",
                90,
                "manual",
                "中间-稳定收入低负债转人工",
                all_of(
                    condition("income_stability_score", "ge", 80),
                    condition("debt_service_ratio", "le", 0.3),
                    condition("a_card_score", "ge", 650),
                ),
                "M_MID_STABLE",
            ),
            policy_node(
                "high_09_accept",
                "segment_high",
                90,
                "accept",
                "高分-低杠杆客户通过",
                all_of(
                    condition("existing_loan_count", "le", 1),
                    condition("credit_card_utilization", "le", 0.3),
                    condition("pboc_query_count_3m", "le", 2),
                ),
                "A_HIGH_LOW_LEVERAGE",
            ),
        ]
    )
    return nodes


def main() -> None:
    """Create the draft and strategy, then run and verify one backtest."""
    username = os.getenv("RISKFLOW_USERNAME", "xiaoyuyu")
    password = os.getenv("RISKFLOW_PASSWORD")
    if not password:
        raise SystemExit("Set RISKFLOW_PASSWORD before running this script.")

    nodes = build_nodes()
    type_counts = Counter(item["node_type"] for item in nodes)
    if len(nodes) < 30 or type_counts["block"] <= len(nodes) / 2:
        raise SystemExit("Policy must contain at least 30 nodes and a block majority.")
    policy = PolicySpec.from_dict({"name": POLICY_NAME, "version": POLICY_VERSION, "nodes": nodes})
    roots = [node for node in policy.nodes if node.parent_id is None]
    if len(roots) != 1:
        raise SystemExit(f"Policy must have exactly one root, got {len(roots)}.")
    children: dict[str, list[str]] = {}
    for node in policy.nodes:
        if node.parent_id:
            children.setdefault(node.parent_id, []).append(node.id)
    reachable: set[str] = set()
    stack = [roots[0].id]
    while stack:
        node_id = stack.pop()
        if node_id in reachable:
            continue
        reachable.add(node_id)
        stack.extend(children.get(node_id, []))
    if reachable != {node.id for node in policy.nodes}:
        missing = sorted({node.id for node in policy.nodes} - reachable)
        raise SystemExit(f"Disconnected nodes: {missing}")
    accept_nodes = [node for node in policy.nodes if node.node_type.value == "accept"]
    if len(accept_nodes) != 1:
        raise SystemExit(f"Expected exactly 1 accept node, got {len(accept_nodes)}.")
    if any(node.next_id is not None or children.get(node.id) for node in accept_nodes):
        raise SystemExit("Accept nodes must be terminal leaves without next nodes.")
    leaf_only_nodes = [
        node for node in policy.nodes if node.node_type.value in {"accept", "manual"}
    ]
    if any(node.next_id is not None or children.get(node.id) for node in leaf_only_nodes):
        raise SystemExit("Accept/manual nodes must be terminal leaves without next nodes.")
    canonical_nodes = policy.to_dict()["nodes"]

    payload = {
        "name": POLICY_NAME,
        "version": POLICY_VERSION,
        "min_sample": 30,
        "nodes": canonical_nodes,
    }
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30.0) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": password},
        )
        login.raise_for_status()
        if login.json()["user"]["must_change_password"]:
            raise SystemExit("The user must change the initial password before creating a policy.")

        mine = client.get("/api/v1/strategies", params={"scope": "mine"}).json()["strategies"]
        existing = next((item for item in mine if item["name"] == POLICY_NAME), None)
        if existing:
            strategy = client.get(f"/api/v1/strategies/{existing['id']}").json()
            current_version = strategy["current_version"]
            draft_id = current_version["source_draft_id"]
            validation_issues = 0
            validation_warnings = 0
            reused = True
            if current_version["spec"]["nodes"] != canonical_nodes:
                draft_response = client.get(f"/api/v1/policy-drafts/{draft_id}")
                draft_response.raise_for_status()
                draft = draft_response.json()
                saved = client.put(
                    f"/api/v1/policy-drafts/{draft_id}",
                    json={
                        "revision": draft["revision"],
                        "name": draft["name"],
                        "version": draft["version"],
                        "min_sample": draft["min_sample"],
                        "nodes": canonical_nodes,
                    },
                )
                saved.raise_for_status()
                saved_draft = saved.json()
                validation = client.post(f"/api/v1/policy-drafts/{draft_id}/validate")
                validation.raise_for_status()
                validation_payload = validation.json()
                if not validation_payload["valid"]:
                    raise SystemExit(f"Validation failed: {validation_payload['issues']}")
                major, minor, patch = (int(part) for part in current_version["version"].split("."))
                version_response = client.post(
                    f"/api/v1/strategies/{strategy['id']}/versions",
                    json={
                        "draft_id": draft_id,
                        "revision": saved_draft["revision"],
                        "version": f"{major}.{minor}.{patch + 1}",
                    },
                )
                version_response.raise_for_status()
                strategy = client.get(f"/api/v1/strategies/{strategy['id']}").json()
        else:
            draft_response = client.post("/api/v1/policy-drafts", json=payload)
            draft_response.raise_for_status()
            draft = draft_response.json()

            validation = client.post(f"/api/v1/policy-drafts/{draft['id']}/validate")
            validation.raise_for_status()
            validation_payload = validation.json()
            if not validation_payload["valid"]:
                raise SystemExit(f"Validation failed: {validation_payload['issues']}")

            strategy_response = client.post(
                "/api/v1/strategies",
                json={
                    "draft_id": draft["id"],
                    "revision": draft["revision"],
                    "name": POLICY_NAME,
                    "description": (
                        "中征信评分按550/720分为低、中、高三组，" "配置差异化阻断、人工和通过规则。"
                    ),
                    "version": POLICY_VERSION,
                    "in_library": True,
                    "visibility": "private",
                },
            )
            strategy_response.raise_for_status()
            strategy = strategy_response.json()
            draft_id = draft["id"]
            validation_issues = len(validation_payload["issues"])
            validation_warnings = len(validation_payload["warnings"])
            reused = False

        run_response = client.post(
            f"/api/v1/strategies/{strategy['id']}/backtests",
            json={
                "dataset_id": "risk_test_wide",
                "split": "all",
                "manual_resolution": "separate",
                "min_sample": 30,
            },
        )
        run_response.raise_for_status()
        run = run_response.json()
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            status_response = client.get(f"/api/v1/backtests/{run['id']}")
            status_response.raise_for_status()
            run = status_response.json()
            if run["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
                break
            time.sleep(0.4)

        if run["status"] != "COMPLETED" or not run.get("result"):
            raise SystemExit(f"Backtest did not complete: {run['status']} {run.get('error')}")

        summary = run["result"]["summary"]
        print(f"draft_id={draft_id}")
        print(f"strategy_id={strategy['id']}")
        print(f"run_id={run['id']}")
        print(f"reused={reused}")
        print(f"version={strategy['current_version']['version']}")
        print(f"nodes={len(nodes)} types={dict(type_counts)}")
        print(
            "summary="
            f"total:{summary['total']}, approval:{summary['approval_rate']:.4f}, "
            f"block:{summary['block_rate']:.4f}, manual:{summary['manual_rate']:.4f}, "
            f"bad_capture:{summary['bad_capture']:.4f}, "
            f"remaining_bad_rate:{summary['remaining_bad_rate']:.4f}"
        )
        print(f"validation_issues={validation_issues}, warnings={validation_warnings}")


if __name__ == "__main__":
    main()
