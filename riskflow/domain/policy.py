"""Versioned policy and editable rule-tree domain objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PolicyAction(str, Enum):
    """Final action attached to a rule node."""

    ACCEPT = "accept"
    REJECT = "reject"
    BLOCK = "block"
    MANUAL = "manual"
    PASS = "pass"

    @property
    def is_intercept(self) -> bool:
        """Whether this action removes the matched rows from later rules."""
        return self in (PolicyAction.REJECT, PolicyAction.BLOCK)

    @property
    def is_terminal(self) -> bool:
        """Whether this action closes the decision path."""
        return self in (
            PolicyAction.ACCEPT,
            PolicyAction.REJECT,
            PolicyAction.BLOCK,
            PolicyAction.MANUAL,
        )


@dataclass
class RuleNode:
    """A stable rule node; tree position and execution order are separate."""

    id: str
    parent_id: str | None
    order: int
    action: PolicyAction
    tag: str
    condition: dict[str, Any] = field(default_factory=dict)
    expr: str | None = None
    reason_code: str = ""
    owner: str = ""
    note: str = ""

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> RuleNode:
        """Build a node from a JSON-compatible mapping."""
        action = value.get("action", value.get("type", "reject"))
        try:
            action = PolicyAction(str(action).lower())
        except ValueError as error:
            raise ValueError(f"Unknown policy action {action!r}") from error
        parent = value.get("parent_id", value.get("parent"))
        return cls(
            id=str(value["id"]),
            parent_id=(str(parent) if parent not in (None, 0, "", "root") else None),
            order=int(value.get("order", 0)),
            action=action,
            tag=str(value.get("tag") or value["id"]),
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
            "order": self.order,
            "action": self.action.value,
            "tag": self.tag,
            "condition": self.condition,
            "expr": self.expr,
            "reason_code": self.reason_code,
            "owner": self.owner,
            "note": self.note,
        }


@dataclass
class PolicySpec:
    """Editable policy specification."""

    name: str
    version: str
    nodes: list[RuleNode] = field(default_factory=list)
    min_sample: int = 30

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> PolicySpec:
        """Build a policy from a draft response or stored JSON."""
        return cls(
            name=str(value.get("name") or "未命名策略"),
            version=str(value.get("version") or "0.1.0"),
            nodes=[RuleNode.from_dict(node) for node in value.get("nodes", [])],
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
