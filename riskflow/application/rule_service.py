"""Rule-library application service and insertion into policy drafts."""

from __future__ import annotations

import uuid
from typing import Any

from riskflow.adapters.persistence.audit_store import AuditStore
from riskflow.adapters.persistence.rule_store import RuleStore
from riskflow.application.access_policy import can_edit, can_view
from riskflow.application.store import AppStore
from riskflow.domain.policy import (
    PolicyNodeType,
    PolicySpec,
    RuleNode,
    normalize_node_type,
    suggest_node_order,
)
from riskflow.engine.compiler import compile_policy


class RuleService:
    """Manage reusable rules and copy them into editable policies."""

    def __init__(self, store: RuleStore, drafts: AppStore, audit: AuditStore) -> None:
        self.store = store
        self.drafts = drafts
        self.audit = audit

    def list_rules(
        self,
        user: dict[str, Any],
        *,
        scope: str = "mine",
        query: str = "",
    ) -> list[dict[str, Any]]:
        normalized = query.strip().casefold()
        results = []
        for rule in self.store.list_all():
            if not can_view(user, rule):
                continue
            if scope == "mine" and rule["owner_user_id"] != user["id"]:
                continue
            if scope == "shared" and (
                rule["owner_user_id"] == user["id"] or rule["visibility"] != "shared"
            ):
                continue
            haystack = (
                f"{rule['name']} {rule['description']} {rule['category']} "
                f"{rule['reason_code']} {' '.join(rule['tags'])}"
            ).casefold()
            if normalized and normalized not in haystack:
                continue
            results.append(rule)
        return results

    def get_visible(self, user: dict[str, Any], rule_id: str) -> dict[str, Any]:
        rule = self.store.get(rule_id)
        if rule["deleted_at"] or not can_view(user, rule):
            raise KeyError(f"Unknown rule: {rule_id}")
        return rule

    def create(
        self,
        *,
        user: dict[str, Any],
        payload: dict[str, Any],
        ip_address: str = "",
    ) -> dict[str, Any]:
        self._validate_rule(payload)
        node_type = self._node_type(payload)
        rule = self.store.create(
            owner_user_id=user["id"],
            name=payload["name"].strip(),
            description=payload.get("description", "").strip(),
            category=payload.get("category", "通用").strip(),
            node_type=node_type.value,
            condition=payload.get("condition", {}),
            expr=payload.get("expr"),
            reason_code=payload.get("reason_code", "").strip(),
            tags=payload.get("tags", []),
            visibility=payload.get("visibility", "private"),
            team_id=payload.get("team_id"),
        )
        self.audit.record(
            actor_user_id=user["id"],
            action="rule.create",
            entity_type="rule",
            entity_id=rule["id"],
            details={"visibility": rule["visibility"]},
            ip_address=ip_address,
        )
        return rule

    def update(
        self,
        *,
        user: dict[str, Any],
        rule_id: str,
        payload: dict[str, Any],
        ip_address: str = "",
    ) -> dict[str, Any]:
        rule = self.store.get(rule_id)
        if rule["deleted_at"]:
            raise KeyError(f"Unknown rule: {rule_id}")
        if not can_edit(user, rule):
            raise PermissionError("Rule is read-only")
        merged = {
            **rule,
            **{key: value for key, value in payload.items() if value is not None},
        }
        self._validate_rule(merged)
        updates = dict(payload)
        if "node_type" in updates or "action" in updates:
            updates["node_type"] = self._node_type(merged).value
            updates.pop("action", None)
        updated = self.store.update(rule_id, **updates)
        self.audit.record(
            actor_user_id=user["id"],
            action="rule.update",
            entity_type="rule",
            entity_id=rule_id,
            details={"visibility": updated["visibility"]},
            ip_address=ip_address,
        )
        return updated

    def delete(
        self,
        *,
        user: dict[str, Any],
        rule_id: str,
        ip_address: str = "",
    ) -> dict[str, Any]:
        rule = self.store.get(rule_id)
        if not can_edit(user, rule):
            raise PermissionError("Rule is read-only")
        deleted = self.store.soft_delete(rule_id)
        self.audit.record(
            actor_user_id=user["id"],
            action="rule.delete",
            entity_type="rule",
            entity_id=rule_id,
            ip_address=ip_address,
        )
        return deleted

    def insert_into_draft(
        self,
        *,
        user: dict[str, Any],
        draft_id: str,
        rule_id: str,
        parent_id: str | None,
        order: int,
        ip_address: str = "",
    ) -> dict[str, Any]:
        rule = self.get_visible(user, rule_id)
        draft = self.drafts.get_draft(draft_id)
        if user["role"] != "admin" and draft.owner_user_id != user["id"]:
            raise PermissionError("Policy draft is read-only")
        nodes = draft.spec.nodes
        if parent_id is not None and parent_id not in {node.id for node in nodes}:
            raise ValueError("Parent node does not exist")
        node_type = PolicyNodeType(rule["node_type"])
        resolved_order = suggest_node_order(nodes, parent_id, node_type, order)
        node = RuleNode(
            id=f"n_{uuid.uuid4().hex[:12]}",
            parent_id=parent_id,
            order=resolved_order,
            node_type=node_type,
            tag=rule["name"],
            condition=rule["condition"],
            expr=rule["expr"],
            reason_code=rule["reason_code"],
            owner=user["display_name"],
            note=f"rule_library:{rule['id']}",
        )
        next_policy = PolicySpec(
            name=draft.name,
            version=draft.version,
            nodes=[*nodes, node],
            min_sample=draft.spec.min_sample,
        )
        columns: set[str] = set()
        for item in next_policy.nodes:
            columns.update(_condition_fields(item.condition))
        plan = compile_policy(next_policy, columns)
        if not plan.valid:
            raise ValueError("; ".join(issue.message for issue in plan.issues))
        saved = self.drafts.update_draft(draft_id, draft.revision, next_policy)
        self.audit.record(
            actor_user_id=user["id"],
            action="rule.insert",
            entity_type="policy_draft",
            entity_id=draft_id,
            details={"rule_id": rule_id, "node_id": node.id},
            ip_address=ip_address,
        )
        return saved.to_dict()

    def _validate_rule(self, payload: dict[str, Any]) -> None:
        name = str(payload.get("name", "")).strip()
        if not name:
            raise ValueError("Rule name is required")
        node_type = self._node_type(payload)
        condition = payload.get("condition") or {}
        expr = payload.get("expr")
        if not condition and not expr:
            raise ValueError("Rule must contain a condition or expression")
        node = RuleNode(
            id="preview",
            parent_id=None,
            order=0,
            node_type=node_type,
            tag=name,
            condition=condition,
            expr=expr,
            reason_code=payload.get("reason_code", ""),
        )
        plan = compile_policy(
            PolicySpec(name=name, version="0.0.0", nodes=[node]),
            set(_condition_fields(condition)),
        )
        if not plan.valid:
            raise ValueError("; ".join(issue.message for issue in plan.issues))

    @staticmethod
    def _node_type(payload: dict[str, Any]) -> PolicyNodeType:
        """Read the canonical node type while accepting legacy action payloads."""
        return normalize_node_type(
            payload.get("node_type"),
            payload.get("action"),
        )


def _condition_fields(condition: dict[str, Any]) -> list[str]:
    found: list[str] = []
    if not isinstance(condition, dict):
        return found
    field = condition.get("field")
    if field:
        found.append(str(field))
    for key in ("all", "any"):
        for child in condition.get(key, []) or []:
            found.extend(_condition_fields(child))
    if isinstance(condition.get("not"), dict):
        found.extend(_condition_fields(condition["not"]))
    return found
