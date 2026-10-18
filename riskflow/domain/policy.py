"""Versioned policy and editable rule-tree domain objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PolicyNodeType(str, Enum):
    """Unified executable node type in a policy tree."""

    ACCEPT = "accept"
    BLOCK = "block"
    MANUAL = "manual"
    BRANCH = "branch"

    @property
    def is_intercept(self) -> bool:
        """Whether the node removes matched rows with a block decision."""
        return self is PolicyNodeType.BLOCK

    @property
    def is_decision(self) -> bool:
        """Whether the node records a terminal decision for matched rows."""
        return self in (
            PolicyNodeType.ACCEPT,
            PolicyNodeType.BLOCK,
            PolicyNodeType.MANUAL,
        )

    @property
    def is_leaf_only(self) -> bool:
        """Whether the node may never own child nodes."""
        return self in (PolicyNodeType.ACCEPT, PolicyNodeType.MANUAL)


def normalize_node_type(value: object, action: object | None = None) -> PolicyNodeType:
    """Normalize current and legacy node/action values into one node type."""
    raw_node_type = str(value or "").strip().lower()
    raw_action = str(action or "").strip().lower()
    aliases = {"reject": "block", "pass": "branch"}

    if raw_node_type in PolicyNodeType._value2member_map_:
        return PolicyNodeType(raw_node_type)
    if raw_node_type in aliases:
        return PolicyNodeType(aliases[raw_node_type])
    if raw_node_type in {"", "rule"}:
        candidate = aliases.get(raw_action, raw_action)
        if candidate in PolicyNodeType._value2member_map_:
            return PolicyNodeType(candidate)
        if not candidate:
            return PolicyNodeType.BLOCK
    if raw_node_type == "split":
        return PolicyNodeType.BRANCH
    raise ValueError(f"Unknown policy node type {value!r}")


PolicyAction = PolicyNodeType


@dataclass
class RuleNode:
    """A stable rule node; tree position and execution order are separate."""

    id: str
    parent_id: str | None
    order: int
    tag: str
    node_type: PolicyNodeType = PolicyNodeType.BLOCK
    next_id: str | None = None
    condition: dict[str, Any] = field(default_factory=dict)
    expr: str | None = None
    reason_code: str = ""
    owner: str = ""
    note: str = ""

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> RuleNode:
        """Build a node from a JSON-compatible mapping."""
        action = value.get("action", value.get("type"))
        node_type = normalize_node_type(value.get("node_type"), action)
        parent = value.get("parent_id", value.get("parent"))
        return cls(
            id=str(value["id"]),
            parent_id=(str(parent) if parent not in (None, 0, "", "root") else None),
            next_id=(
                str(value["next_id"]) if value.get("next_id") not in (None, 0, "", "root") else None
            ),
            order=int(value.get("order", 0)),
            tag=str(value.get("tag") or value["id"]),
            node_type=node_type,
            condition=dict(value.get("condition") or {}),
            expr=value.get("expr"),
            reason_code=str(value.get("reason_code") or ""),
            owner=str(value.get("owner") or ""),
            note=str(value.get("note") or ""),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible node mapping."""
        return {
            "id": self.id,
            "parent_id": self.parent_id,
            "next_id": self.next_id,
            "order": self.order,
            "tag": self.tag,
            "node_type": self.node_type.value,
            "condition": self.condition,
            "expr": self.expr,
            "reason_code": self.reason_code,
            "owner": self.owner,
            "note": self.note,
        }


def _normalize_policy_nodes(raw_nodes: object) -> list[RuleNode]:
    """Flatten legacy classification nodes and unify every executable node type."""
    if not isinstance(raw_nodes, list):
        return []
    source = [dict(node) for node in raw_nodes if isinstance(node, dict)]
    by_parent: dict[str | None, list[dict[str, Any]]] = {}
    for node in source:
        parent = node.get("parent_id", node.get("parent"))
        parent_id = str(parent) if parent not in (None, 0, "", "root") else None
        node["_parent_id"] = parent_id
        by_parent.setdefault(parent_id, []).append(node)
    for siblings in by_parent.values():
        siblings.sort(key=lambda item: (int(item.get("order", 0)), str(item.get("id", ""))))

    normalized: list[RuleNode] = []
    visited: set[str] = set()

    def node_type(node: dict[str, Any]) -> PolicyNodeType:
        return normalize_node_type(
            node.get("node_type"),
            node.get("action", node.get("type")),
        )

    def append_node(node: dict[str, Any], parent_id: str | None, order: int) -> None:
        node_id = str(node["id"])
        if node_id in visited:
            return
        visited.add(node_id)
        payload = {
            **node,
            "parent_id": parent_id,
            "order": order,
            "node_type": node_type(node).value,
        }
        normalized.append(RuleNode.from_dict(payload))

    def walk(parent_id: str | None) -> None:
        expanded: list[dict[str, Any]] = []
        for node in by_parent.get(parent_id, []):
            raw_type = str(node.get("node_type") or "").strip().lower()
            if raw_type == "split":
                for branch in by_parent.get(str(node["id"]), []):
                    expanded.append({**branch, "_parent_id": parent_id})
            elif str(node["id"]) not in visited:
                expanded.append(node)
        for index, node in enumerate(expanded, start=1):
            append_node(node, parent_id, index * 10)
            walk(str(node["id"]))

    walk(None)

    # Preserve malformed or orphaned trees so the compiler can report actionable issues.
    for node in source:
        if str(node["id"]) not in visited and str(node.get("node_type") or "").lower() != "split":
            append_node(node, node.get("_parent_id"), int(node.get("order", 0)))
    return link_funnel_nodes(normalized)


def link_funnel_nodes(nodes: list[RuleNode]) -> list[RuleNode]:
    """Materialize same-scope order as an explicit residual funnel chain."""
    groups: dict[str | None, list[RuleNode]] = {}
    for node in nodes:
        groups.setdefault(node.parent_id, []).append(node)
    for siblings in groups.values():
        siblings.sort(key=lambda item: (item.order, item.id))
        for index, node in enumerate(siblings):
            node.next_id = siblings[index + 1].id if index + 1 < len(siblings) else None
    return nodes


def suggest_node_order(
    nodes: list[RuleNode],
    parent_id: str | None,
    node_type: PolicyNodeType,
    requested_order: int = 0,
) -> int:
    """Return an order that keeps leaf-only nodes at the end of their funnel."""
    siblings = sorted(
        (node for node in nodes if node.parent_id == parent_id),
        key=lambda item: (item.order, item.id),
    )
    terminal = [node for node in siblings if node.node_type.is_leaf_only]
    if node_type.is_leaf_only:
        if terminal:
            raise ValueError("同一漏斗链只能有一个末端 manual/accept 节点；请先调整现有叶节点。")
        return max((node.order for node in siblings), default=0) + 10
    if terminal:
        return min(node.order for node in terminal) - 1
    return requested_order or max((node.order for node in siblings), default=0) + 10


@dataclass
class PolicySpec:
    """Editable policy specification."""

    name: str
    version: str
    nodes: list[RuleNode] = field(default_factory=list)
    min_sample: int = 30

    def __post_init__(self) -> None:
        """Keep the residual funnel chain synchronized with sibling order."""
        link_funnel_nodes(self.nodes)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> PolicySpec:
        """Build a policy from a draft response or stored JSON."""
        return cls(
            name=str(value.get("name") or "未命名策略"),
            version=str(value.get("version") or "0.1.0"),
            nodes=_normalize_policy_nodes(value.get("nodes", [])),
            min_sample=int(value.get("min_sample", 30)),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible specification."""
        return {
            "name": self.name,
            "version": self.version,
            "min_sample": self.min_sample,
            "nodes": [node.to_dict() for node in self.nodes],
        }

    @property
    def node_map(self) -> dict[str, RuleNode]:
        """Return nodes keyed by stable ID."""
        return {node.id: node for node in self.nodes}


@dataclass
class PolicyDraft:
    """A mutable policy draft stored in the application database."""

    id: str
    name: str
    version: str
    revision: int
    status: str
    spec: PolicySpec
    owner_user_id: str | None = None
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Return the API representation of a draft."""
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "revision": self.revision,
            "status": self.status,
            "owner_user_id": self.owner_user_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "nodes": [node.to_dict() for node in self.spec.nodes],
            "min_sample": self.spec.min_sample,
        }


@dataclass
class ValidationIssue:
    """A validation finding attached to one or more policy nodes."""

    code: str
    severity: str
    message: str
    node_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible issue."""
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "node_ids": self.node_ids,
        }


def validate_leaf_structure(policy: PolicySpec) -> list[ValidationIssue]:
    """Return structural issues for terminal node types used as parents."""
    children_by_parent: dict[str, list[str]] = {}
    for node in policy.nodes:
        if node.parent_id:
            children_by_parent.setdefault(node.parent_id, []).append(node.id)
    issues: list[ValidationIssue] = []
    for node in policy.nodes:
        children = children_by_parent.get(node.id, [])
        if node.node_type.is_leaf_only and children:
            issues.append(
                ValidationIssue(
                    code="LEAF_NODE_HAS_CHILDREN",
                    severity="error",
                    message="ACCEPT/MANUAL 节点必须是叶子节点，不能包含子节点。",
                    node_ids=[node.id, *children],
                )
            )
        if node.node_type.is_leaf_only and node.next_id is not None:
            issues.append(
                ValidationIssue(
                    code="LEAF_NODE_HAS_SUCCESSOR",
                    severity="error",
                    message="ACCEPT/MANUAL 节点必须位于漏斗链末端，next_id 必须为空。",
                    node_ids=[node.id, node.next_id],
                )
            )
    return issues


@dataclass
class PolicyProposal:
    """A proposed draft mutation that must be applied explicitly."""

    id: str
    session_id: str
    draft_id: str
    base_revision: int
    operations: list[dict[str, Any]]
    message: str
    status: str = "pending"
    created_at: str = ""
    applied_revision: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible proposal."""
        return {
            "id": self.id,
            "session_id": self.session_id,
            "draft_id": self.draft_id,
            "base_revision": self.base_revision,
            "operations": self.operations,
            "message": self.message,
            "status": self.status,
            "created_at": self.created_at,
            "applied_revision": self.applied_revision,
        }
