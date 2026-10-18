"""Deterministic natural-language to policy-patch parsing.

The parser is intentionally conservative: if a field, operator, or value
cannot be identified, the agent asks a clarification instead of guessing.
An LLM adapter can produce the same structured PolicyPatch contract later.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

ALIASES = {
    "人行征信评分": "pboc_credit_score",
    "人行评分": "pboc_credit_score",
    "征信评分": "pboc_credit_score",
    "中征信评分": "pboc_credit_score",
    "a卡评分": "a_card_score",
    "A卡评分": "a_card_score",
    "a 卡评分": "a_card_score",
    "收入负债比": "debt_service_ratio",
    "负债收入比": "debt_service_ratio",
    "债务收入比": "debt_service_ratio",
    "贷记卡使用率": "credit_card_utilization",
    "信用卡使用率": "credit_card_utilization",
    "额度使用率": "credit_card_utilization",
    "贷款查询次数": "pboc_query_count_3m",
    "查询次数": "pboc_query_count_3m",
    "逾期次数": "pboc_overdue_count_12m",
    "历史逾期账户": "pboc_hist_overdue_accounts",
    "历史逾期": "pboc_hist_overdue_accounts",
    "收入稳定性": "income_stability_score",
    "月收入": "monthly_income",
    "黑名单": "fraud_blacklist_flag",
    "反欺诈评分": "fraud_model_score",
    "欺诈评分": "fraud_model_score",
    "设备风险分": "device_model_risk_score",
    "设备风险": "device_model_risk_score",
}


OPERATORS = [
    ("不低于", "ge"),
    ("不少于", "ge"),
    ("大于等于", "ge"),
    (">=", "ge"),
    ("不高于", "le"),
    ("不超过", "le"),
    ("小于等于", "le"),
    ("<=", "le"),
    ("低于", "lt"),
    ("小于", "lt"),
    ("<", "lt"),
    ("高于", "gt"),
    ("大于", "gt"),
    ("超过", "gt"),
    ("超出", "gt"),
    (">", "gt"),
    ("等于", "eq"),
    ("==", "eq"),
    ("=", "eq"),
]


def _operator_and_value(text: str) -> tuple[str, float] | None:
    """Extract one operator and numeric value from a phrase."""
    for token, operator in OPERATORS:
        match = re.search(
            re.escape(token) + r"\s*(-?\d+(?:\.\d+)?)",
            text,
        )
        if match:
            return operator, float(match.group(1))
    return None


def _field(text: str, field_dtypes: dict[str, str]) -> str | None:
    """Find an explicit field or a known Chinese field alias."""
    for field_name in sorted(field_dtypes):
        if re.search(rf"(?<![a-zA-Z0-9_]){re.escape(field_name)}(?![a-zA-Z0-9_])", text):
            return field_name
    lowered = text.lower()
    for alias in sorted(ALIASES, key=len, reverse=True):
        if alias.lower() in lowered:
            return ALIASES[alias]
    if "评分" in text:
        return "pboc_credit_score"
    return None


def _node_type(text: str) -> str:
    """Map Chinese action words to a unified policy node type."""
    if "阻断" in text or "黑名单" in text:
        return "block"
    if "人工" in text or "复核" in text:
        return "manual"
    if "通过" in text or "接受" in text:
        return "accept"
    return "block"


def _node_id() -> str:
    """Create a stable-looking new node identifier."""
    return f"n_{uuid.uuid4().hex[:8]}"


def parse_add_rule(
    text: str,
    field_dtypes: dict[str, str],
    existing_nodes: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Parse an add-rule request into one add_node operation."""
    parts = re.split(r"且|并且|\band\b", text, flags=re.IGNORECASE)
    clauses = []
    for part in parts:
        field = _field(part, field_dtypes)
        parsed = _operator_and_value(part)
        if not field or parsed is None:
            continue
        operator, raw_value = parsed
        value: int | float = (
            int(raw_value)
            if field_dtypes.get(field) == "INTEGER" and raw_value.is_integer()
            else raw_value
        )
        clauses.append({"field": field, "operator": operator, "value": value})
    if not clauses:
        return None

    node_type = _node_type(text)
    condition = clauses[0] if len(clauses) == 1 else {"all": clauses}
    max_order = max((int(node.get("order", 0)) for node in existing_nodes), default=0)
    tag = re.sub(r"^(请|帮我|给我)?(新增|添加|插入)(一条|一个)?(规则|节点)?[:：]?", "", text)
    tag = tag.strip(" 。；;") or f"{clauses[0]['field']} 规则"
    node = {
        "id": _node_id(),
        "parent_id": None,
        "order": max_order + 10,
        "node_type": node_type,
        "tag": tag[:48],
        "condition": condition,
        "expr": None,
        "reason_code": f"R_AGENT_{clauses[0]['field'].upper()}_{clauses[0]['operator'].upper()}",
        "owner": "agent",
        "note": f"由自然语言指令生成：{text}",
    }
    return {"op": "add_node", "node": node}


def parse_move(text: str) -> dict[str, Any] | None:
    """Parse a simple move command by node IDs."""
    match = re.search(
        r"(?:移动|挂到)\s*([A-Za-z0-9_-]+)\s*(?:到|至|到父节点)\s*([A-Za-z0-9_-]+)", text
    )
    if not match:
        return None
    return {
        "op": "move_node",
        "node_id": match.group(1),
        "parent_id": match.group(2),
    }


def parse_delete(text: str) -> dict[str, Any] | None:
    """Parse a simple delete-node command."""
    match = re.search(r"(?:删除|移除)\s*([A-Za-z0-9_-]+)", text)
    if not match:
        return None
    return {"op": "delete_node", "node_id": match.group(1)}


def parse_update_rule(
    text: str,
    field_dtypes: dict[str, str],
    existing_nodes: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Parse a threshold/action update for an existing named node."""
    if not any(word in text for word in ("修改", "调整", "改为", "调到")):
        return None
    target = None
    id_match = re.search(r"\b(n_[A-Za-z0-9_-]+)\b", text)
    if id_match:
        target = next(
            (node for node in existing_nodes if node.get("id") == id_match.group(1)),
            None,
        )
    if target is None:
        for node in existing_nodes:
            tag = str(node.get("tag") or "")
            if tag and tag in text:
                target = node
                break
    if target is None:
        return None

    merged = {**target}
    field = _field(text, field_dtypes)
    parsed = _operator_and_value(text)
    if parsed is None:
        value_match = re.search(r"(?:改为|调整为|调到|修改为)\s*(-?\d+(?:\.\d+)?)", text)
        if value_match:
            old = target.get("condition", {})
            old_clause = old if isinstance(old, dict) and old.get("operator") else None
            operator = old_clause.get("operator", "lt") if old_clause else "lt"
            parsed = (operator, float(value_match.group(1)))
    if parsed is None:
        return None
    operator, raw_value = parsed
    if field is None:
        old_clause = target.get("condition", {})
        field = old_clause.get("field") if isinstance(old_clause, dict) else None
    if field is None:
        return None
    value: int | float = (
        int(raw_value)
        if field_dtypes.get(field) == "INTEGER" and raw_value.is_integer()
        else raw_value
    )
    merged["condition"] = {"field": field, "operator": operator, "value": value}
    if any(word in text for word in ("拒绝", "阻断", "人工", "通过")):
        merged["node_type"] = _node_type(text)
    return {
        "op": "update_node",
        "node_id": target["id"],
        "node": merged,
    }


def parse_split(text: str) -> str:
    """Parse a sample split from a backtest request."""
    lowered = text.lower()
    if "oot" in lowered or "外样本" in text or "时间外" in text:
        return "oot"
    if "valid" in lowered or "验证" in text:
        return "valid"
    if "train" in lowered or "训练" in text:
        return "train"
    return "all"
