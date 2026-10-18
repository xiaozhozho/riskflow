"""Compile a policy draft into an explicit, validated execution plan."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from riskflow.domain.policy import PolicyAction, PolicySpec, RuleNode, ValidationIssue

SUPPORTED_OPERATORS = {
    "eq",
    "ne",
    "lt",
    "le",
    "gt",
    "ge",
    "in",
    "not_in",
    "between",
    "is_null",
    "not_null",
    "contains",
}


@dataclass
class CompiledPlan:
    """A policy with explicit execution order and parent/child relationships."""

    policy: PolicySpec
    ordered: list[RuleNode]
    children: dict[str | None, list[RuleNode]]
    issues: list[ValidationIssue] = field(default_factory=list)
    warnings: list[ValidationIssue] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        """Whether the plan may be executed."""
        return not any(issue.severity == "error" for issue in self.issues)

    def execution_plan(self) -> list[dict[str, Any]]:
        """Return a UI-friendly execution plan."""
        return [
            {
                "order": index,
                "node_id": node.id,
                "tag": node.tag,
                "action": node.action.value,
                "parent_id": node.parent_id,
                "reason_code": node.reason_code,
            }
            for index, node in enumerate(self.ordered, start=1)
        ]


def _iter_conditions(condition: dict[str, Any]) -> Iterable[dict[str, Any]]:
    """Yield leaf condition clauses from a nested all/any condition."""
    if not condition:
        return
    if "all" in condition:
        for child in condition["all"]:
            yield from _iter_conditions(child)
        return
    if "any" in condition:
        for child in condition["any"]:
            yield from _iter_conditions(child)
        return
    if "not" in condition:
        yield from _iter_conditions(condition["not"])
        return
    yield condition


def _check_condition(
    condition: dict[str, Any],
    node_id: str,
    columns: set[str],
) -> list[ValidationIssue]:
    """Validate a structured condition recursively."""
    issues: list[ValidationIssue] = []
    if not isinstance(condition, dict):
        return [
            ValidationIssue(
                code="CONDITION_INVALID",
                severity="error",
                message="条件必须是对象。",
                node_ids=[node_id],
            )
        ]
    if not condition:
        return [
            ValidationIssue(
                code="CONDITION_EMPTY",
                severity="error",
                message="规则必须包含条件或表达式。",
                node_ids=[node_id],
            )
        ]
    if "all" in condition or "any" in condition or "not" in condition:
        key = "all" if "all" in condition else "any" if "any" in condition else "not"
        children = condition[key]
        if key == "not":
            return _check_condition(children, node_id, columns)
        if not isinstance(children, list) or not children:
            issues.append(
                ValidationIssue(
                    code="CONDITION_GROUP_EMPTY",
                    severity="error",
                    message=f"条件组 {key} 不能为空。",
                    node_ids=[node_id],
                )
            )
            return issues
        for child in children:
            issues.extend(_check_condition(child, node_id, columns))
        return issues

    field = condition.get("field")
    operator = condition.get("operator")
    if not field or field not in columns:
        issues.append(
            ValidationIssue(
                code="FIELD_UNKNOWN",
                severity="error",
                message=f"字段 {field!r} 不在样本字段字典中。",
                node_ids=[node_id],
            )
        )
    if operator not in SUPPORTED_OPERATORS:
        issues.append(
            ValidationIssue(
                code="OPERATOR_UNKNOWN",
                severity="error",
                message=f"不支持的比较操作符: {operator!r}。",
                node_ids=[node_id],
            )
        )
    if operator in {"between", "in", "not_in"}:
        value = condition.get("value")
        if operator == "between" and (not isinstance(value, (list, tuple)) or len(value) != 2):
            issues.append(
                ValidationIssue(
                    code="VALUE_INVALID",
                    severity="error",
                    message="between 条件需要两个边界值。",
                    node_ids=[node_id],
                )
            )
        elif operator in {"in", "not_in"} and not isinstance(value, (list, tuple, set)):
            issues.append(
                ValidationIssue(
                    code="VALUE_INVALID",
                    severity="error",
                    message=f"{operator} 条件需要一个值列表。",
                    node_ids=[node_id],
                )
            )
    elif operator not in {"is_null", "not_null"} and "value" not in condition:
        issues.append(
            ValidationIssue(
                code="VALUE_MISSING",
                severity="error",
                message="比较条件缺少 value。",
                node_ids=[node_id],
            )
        )
    elif operator not in {"is_null", "not_null"} and condition.get("value") is None:
        issues.append(
            ValidationIssue(
                code="VALUE_EMPTY",
                severity="error",
                message="比较条件 value 不能为空。",
                node_ids=[node_id],
            )
        )
    return issues


def compile_policy(
    policy: PolicySpec | dict[str, Any],
    columns: Iterable[str] | None = None,
) -> CompiledPlan:
    """Validate and compile a policy specification.

    The compiler is intentionally independent of a database connection. It
    checks structure and field references; expression execution is checked
    again by the evaluator.
    """
    if not isinstance(policy, PolicySpec):
        policy = PolicySpec.from_dict(policy)
    column_set = set(columns or [])
    issues: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    node_map = {}
    for node in policy.nodes:
        if node.id in node_map:
            issues.append(
                ValidationIssue(
                    code="NODE_DUPLICATE",
                    severity="error",
                    message=f"节点 ID 重复: {node.id}",
                    node_ids=[node.id],
                )
            )
        node_map[node.id] = node
        if not node.condition and not node.expr:
            issues.append(
                ValidationIssue(
                    code="RULE_EMPTY",
                    severity="error",
                    message="规则必须包含结构化条件或表达式。",
                    node_ids=[node.id],
                )
            )
        if node.condition:
            issues.extend(_check_condition(node.condition, node.id, column_set))
        if node.expr is not None:
            try:
                from riskflow.core.schema import validate_expr

                validate_expr(node.expr)
            except (ImportError, ValueError) as error:
                issues.append(
                    ValidationIssue(
                        code="EXPRESSION_INVALID",
                        severity="error",
                        message=f"表达式校验失败: {error}",
                        node_ids=[node.id],
                    )
                )

    for node in policy.nodes:
        if node.parent_id is not None and node.parent_id not in node_map:
            issues.append(
                ValidationIssue(
                    code="PARENT_UNKNOWN",
                    severity="error",
                    message=f"父节点 {node.parent_id!r} 不存在。",
                    node_ids=[node.id],
                )
            )

    # Cycle detection and terminal-node checks.
    for node in policy.nodes:
        seen = set()
        cursor = node
        while cursor.parent_id is not None:
            if cursor.parent_id in seen:
                issues.append(
                    ValidationIssue(
                        code="CYCLE",
                        severity="error",
                        message=f"节点 {node.id} 的父链存在环。",
                        node_ids=[node.id],
                    )
                )
                break
            seen.add(cursor.parent_id)
            parent = node_map.get(cursor.parent_id)
            if parent is None:
                break
            cursor = parent
        if node.action in (PolicyAction.ACCEPT, PolicyAction.MANUAL):
            children = [child for child in policy.nodes if child.parent_id == node.id]
            if children:
                issues.append(
                    ValidationIssue(
                        code="TERMINAL_HAS_CHILDREN",
                        severity="error",
                        message="ACCEPT/MANUAL 节点必须是叶子节点。",
                        node_ids=[node.id] + [child.id for child in children],
                    )
                )

    children: dict[str | None, list[RuleNode]] = {}
    for node in policy.nodes:
        children.setdefault(node.parent_id, []).append(node)
    for siblings in children.values():
        siblings.sort(key=lambda item: (item.order, item.id))
        orders = [item.order for item in siblings]
        if len(orders) != len(set(orders)):
            warnings.append(
                ValidationIssue(
                    code="ORDER_DUPLICATE",
                    severity="warning",
                    message="同一父节点下存在重复 order，将按节点 ID 稳定排序。",
                    node_ids=[item.id for item in siblings],
                )
            )

    ordered = sorted(policy.nodes, key=lambda item: (item.order, item.id))
    return CompiledPlan(policy, ordered, children, issues, warnings)
