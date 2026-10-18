"""SQLite-backed application store for drafts, runs, sessions, and proposals."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from riskflow.application.default_policy import default_policy
from riskflow.domain.policy import (
    PolicyDraft,
    PolicyProposal,
    PolicySpec,
    normalize_node_type,
    validate_leaf_structure,
)


class RevisionConflict(RuntimeError):
    """Raised when an editor tries to save a stale draft revision."""


def _now() -> str:
    """Return a local ISO timestamp for the demo application."""
    return dt.datetime.now().isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    """Create a readable unique identifier."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _json(value: Any) -> str:
    """Serialize JSON consistently for hashes and SQLite."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _normalize_result_payload(result: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize historical reject/pass result payloads to unified node types."""
    if not isinstance(result, dict):
        return result
    node_metrics = result.get("node_metrics") or []
    charts = result.get("charts") or {}
    decisions = charts.get("decisions") or []
    tree = result.get("tree") or {}
    has_legacy = any(
        [
            any("action" in item for item in node_metrics),
            any(item.get("action") in {"reject", "pass"} for item in decisions),
            tree.get("action") in {"reject", "pass"},
        ]
    )

    def normalize_decision(action: object) -> str:
        try:
            return normalize_node_type(action, action).value
        except ValueError:
            return str(action)

    summary = result.get("summary")
    if isinstance(summary, dict):
        if has_legacy:
            summary["block_rate"] = float(summary.get("reject_rate", 0.0)) + float(
                summary.get("block_rate", 0.0)
            )
        summary["reject_rate"] = summary.get("block_rate", summary.get("reject_rate", 0.0))
        intervals = summary.get("confidence_intervals")
        if isinstance(intervals, dict) and "block_rate" not in intervals:
            intervals["block_rate"] = intervals.get("reject_rate")

    for key in ("node_metrics",):
        for item in result.get(key) or []:
            if "node_type" not in item and "action" in item:
                item["node_type"] = normalize_node_type(item.get("action")).value
            if "remaining_total" not in item:
                item["remaining_total"] = max(
                    0,
                    int(item.get("scope_total", 0)) - int(item.get("matched_total", 0)),
                )
            item.pop("action", None)
    for item in charts.get("nodes") or []:
        if "node_type" not in item and "action" in item:
            item["node_type"] = normalize_node_type(item.get("action")).value
        if "remaining_total" not in item:
            item["remaining_total"] = max(
                0,
                int(item.get("scope_total", 0)) - int(item.get("matched_total", 0)),
            )
        item.pop("action", None)

    if decisions:
        merged: dict[str, dict[str, Any]] = {}
        for item in decisions:
            action = normalize_decision(item.get("action"))
            target = merged.setdefault(action, {"action": action, "count": 0, "rate": 0.0})
            target["count"] += int(item.get("count", 0))
            target["rate"] += float(item.get("rate", 0.0))
        charts["decisions"] = sorted(merged.values(), key=lambda item: item["action"])

    counts = result.get("decision_counts")
    if isinstance(counts, dict):
        merged_counts: dict[str, int] = {}
        for action, count in counts.items():
            node_type = normalize_decision(action)
            merged_counts[node_type] = merged_counts.get(node_type, 0) + int(count)
        result["decision_counts"] = merged_counts

    def normalize_tree(node: dict[str, Any]) -> None:
        if "node_type" not in node and "action" in node:
            node["node_type"] = normalize_node_type(node.get("action")).value
        node.pop("action", None)
        for child in node.get("children") or []:
            normalize_tree(child)

    if tree:
        normalize_tree(tree)

    policy = result.get("policy")
    if isinstance(policy, dict):
        result["policy"] = PolicySpec.from_dict(policy).to_dict()
    return result


class AppStore:
    """Persistence boundary for the local application.

    The production implementation can replace this class with PostgreSQL
    repositories without changing the engine or API contracts.
    """

    def __init__(self, path: str | Path) -> None:
        from riskflow.adapters.persistence.migrations import apply_migrations

        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        apply_migrations(self.path)
        self.ensure_seed()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def init_schema(self) -> None:
        """Create the application tables idempotently."""
        from riskflow.adapters.persistence.migrations import apply_migrations

        apply_migrations(self.path)

    def ensure_seed(self) -> None:
        """Create one editable baseline policy when the database is empty."""
        with self._connect() as conn:
            count = conn.execute("SELECT count(*) FROM policy_drafts").fetchone()[0]
        if count == 0:
            self.create_draft(default_policy(), draft_id="draft_baseline")

    def assign_ownerless_resources(self, owner_user_id: str) -> None:
        """Backfill legacy drafts, runs, and sessions to the bootstrap admin."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE policy_drafts SET owner_user_id = ? WHERE owner_user_id IS NULL",
                (owner_user_id,),
            )
            conn.execute(
                "UPDATE backtest_runs SET owner_user_id = ? WHERE owner_user_id IS NULL",
                (owner_user_id,),
            )
            conn.execute(
                "UPDATE agent_sessions SET owner_user_id = ? WHERE owner_user_id IS NULL",
                (owner_user_id,),
            )

    def create_draft(
        self,
        spec: PolicySpec,
        draft_id: str | None = None,
        status: str = "draft",
        owner_user_id: str | None = None,
    ) -> PolicyDraft:
        """Create a new mutable draft."""
        issues = validate_leaf_structure(spec)
        if issues:
            raise ValueError("; ".join(issue.message for issue in issues))
        draft_id = draft_id or _new_id("draft")
        now = _now()
        spec_payload = spec.to_dict()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO policy_drafts
                    (id, name, version, revision, status, spec_json, created_at,
                     updated_at, owner_user_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    draft_id,
                    spec.name,
                    spec.version,
                    1,
                    status,
                    _json(spec_payload),
                    now,
                    now,
                    owner_user_id,
                ),
            )
        return self.get_draft(draft_id)

    def list_drafts(
        self,
        owner_user_id: str | None = None,
        *,
        is_admin: bool = False,
    ) -> list[dict[str, Any]]:
        """List drafts without their full node payload."""
        query = """
            SELECT id, name, version, revision, status, created_at, updated_at,
                   owner_user_id
            FROM policy_drafts
        """
        params: list[Any] = []
        if owner_user_id and not is_admin:
            query += " WHERE owner_user_id = ?"
            params.append(owner_user_id)
        query += " ORDER BY updated_at DESC"
        with self._connect() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [dict(row) for row in rows]

    def get_draft(self, draft_id: str) -> PolicyDraft:
        """Load one draft and parse its specification."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM policy_drafts WHERE id = ?", (draft_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown policy draft: {draft_id}")
        spec = PolicySpec.from_dict(json.loads(row["spec_json"]))
        return PolicyDraft(
            id=row["id"],
            name=row["name"],
            version=row["version"],
            revision=int(row["revision"]),
            status=row["status"],
            spec=spec,
            owner_user_id=row["owner_user_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def update_draft(
        self,
        draft_id: str,
        revision: int,
        spec: PolicySpec,
        status: str | None = None,
    ) -> PolicyDraft:
        """Save a draft using optimistic concurrency."""
        issues = validate_leaf_structure(spec)
        if issues:
            raise ValueError("; ".join(issue.message for issue in issues))
        with self._connect() as conn:
            row = conn.execute(
                "SELECT revision, status FROM policy_drafts WHERE id = ?", (draft_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Unknown policy draft: {draft_id}")
            if int(row["revision"]) != revision:
                raise RevisionConflict(
                    f"Draft revision changed: expected {revision}, current {row['revision']}"
                )
            next_revision = revision + 1
            next_status = status or row["status"]
            conn.execute(
                """
                UPDATE policy_drafts
                SET name = ?, version = ?, revision = ?, status = ?, spec_json = ?, updated_at = ?
                WHERE id = ? AND revision = ?
                """,
                (
                    spec.name,
                    spec.version,
                    next_revision,
                    next_status,
                    _json(spec.to_dict()),
                    _now(),
                    draft_id,
                    revision,
                ),
            )
            conn.commit()
        return self.get_draft(draft_id)

    def set_draft_status(self, draft_id: str, status: str) -> None:
        """Move a draft through the local lifecycle state machine."""
        if status not in {"draft", "review", "approved", "active", "retired"}:
            raise ValueError(f"Unsupported draft status: {status}")
        with self._connect() as conn:
            conn.execute(
                "UPDATE policy_drafts SET status = ?, updated_at = ? WHERE id = ?",
                (status, _now(), draft_id),
            )

    def freeze_version(self, draft_id: str, revision: int) -> dict[str, Any]:
        """Create an immutable version snapshot from an exact draft revision."""
        draft = self.get_draft(draft_id)
        if draft.revision != revision:
            raise RevisionConflict(
                f"Cannot freeze stale revision {revision}; current is {draft.revision}"
            )
        version_id = f"{draft_id}@v{revision}"
        spec_json = _json(draft.spec.to_dict())
        spec_hash = hashlib.sha256(spec_json.encode("utf-8")).hexdigest()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO policy_versions
                    (id, draft_id, revision, spec_json, spec_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (version_id, draft_id, revision, spec_json, spec_hash, _now()),
            )
        return {
            "id": version_id,
            "draft_id": draft_id,
            "revision": revision,
            "spec_hash": spec_hash,
        }

    def list_versions(self, draft_id: str) -> list[dict[str, Any]]:
        """List immutable snapshots for a draft."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, draft_id, revision, spec_hash, created_at
                FROM policy_versions WHERE draft_id = ? ORDER BY revision DESC
                """,
                (draft_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_proposal(
        self,
        session_id: str,
        draft_id: str,
        base_revision: int,
        operations: list[dict[str, Any]],
        message: str,
    ) -> PolicyProposal:
        """Persist a proposed policy mutation."""
        proposal = PolicyProposal(
            id=_new_id("proposal"),
            session_id=session_id,
            draft_id=draft_id,
            base_revision=base_revision,
            operations=operations,
            message=message,
            created_at=_now(),
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO policy_proposals
                    (id, session_id, draft_id, base_revision, operations_json, message, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal.id,
                    session_id,
                    draft_id,
                    base_revision,
                    _json(operations),
                    message,
                    proposal.status,
                    proposal.created_at,
                ),
            )
        return proposal

    def get_proposal(self, proposal_id: str) -> PolicyProposal:
        """Load one proposal."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM policy_proposals WHERE id = ?", (proposal_id,)
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown proposal: {proposal_id}")
        return PolicyProposal(
            id=row["id"],
            session_id=row["session_id"],
            draft_id=row["draft_id"],
            base_revision=int(row["base_revision"]),
            operations=json.loads(row["operations_json"]),
            message=row["message"],
            status=row["status"],
            created_at=row["created_at"],
            applied_revision=row["applied_revision"],
        )

    def pending_proposal(self, session_id: str) -> PolicyProposal | None:
        """Return the newest pending proposal for a session."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM policy_proposals
                WHERE session_id = ? AND status = 'pending'
                ORDER BY created_at DESC LIMIT 1
                """,
                (session_id,),
            ).fetchone()
        return self.get_proposal(row["id"]) if row else None

    def mark_proposal(
        self,
        proposal_id: str,
        status: str,
        applied_revision: int | None = None,
    ) -> None:
        """Mark a proposal applied or rejected."""
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE policy_proposals
                SET status = ?, applied_revision = ?
                WHERE id = ?
                """,
                (status, applied_revision, proposal_id),
            )

    def create_run(
        self,
        draft_id: str,
        revision: int,
        spec: dict[str, Any],
        sample_id: str,
        config: dict[str, Any],
        *,
        owner_user_id: str | None = None,
        strategy_version_id: str | None = None,
        dataset_id: str | None = None,
        triggered_by_name: str | None = None,
    ) -> dict[str, Any]:
        """Create a queued backtest run."""
        run_id = _new_id("run")
        now = _now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO backtest_runs
                    (id, draft_id, revision, spec_json, sample_id, config_json,
                     status, progress, created_at, owner_user_id,
                     strategy_version_id, dataset_id, triggered_by_name)
                VALUES (?, ?, ?, ?, ?, ?, 'QUEUED', 0, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    draft_id,
                    revision,
                    _json(spec),
                    sample_id,
                    _json(config),
                    now,
                    owner_user_id,
                    strategy_version_id,
                    dataset_id or sample_id,
                    triggered_by_name,
                ),
            )
        return self.get_run(run_id)

    def update_run(
        self,
        run_id: str,
        *,
        status: str | None = None,
        progress: int | None = None,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        """Update a run status and result."""
        fields = []
        values: list[Any] = []
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if progress is not None:
            fields.append("progress = ?")
            values.append(int(progress))
        if result is not None:
            fields.append("result_json = ?")
            values.append(_json(result))
        if error is not None:
            fields.append("error = ?")
            values.append(error)
        if status in {"COMPLETED", "FAILED", "CANCELLED"}:
            fields.append("completed_at = ?")
            values.append(_now())
        if not fields:
            return self.get_run(run_id)
        values.append(run_id)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE backtest_runs SET {', '.join(fields)} WHERE id = ?",
                values,
            )
            conn.commit()
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> dict[str, Any]:
        """Load a run and decode JSON fields."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM backtest_runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown run: {run_id}")
        result = _normalize_result_payload(
            json.loads(row["result_json"]) if row["result_json"] else None
        )
        return {
            "id": row["id"],
            "draft_id": row["draft_id"],
            "revision": int(row["revision"]),
            "spec": PolicySpec.from_dict(json.loads(row["spec_json"])).to_dict(),
            "sample_id": row["sample_id"],
            "dataset_id": row["dataset_id"] or row["sample_id"],
            "owner_user_id": row["owner_user_id"],
            "strategy_version_id": row["strategy_version_id"],
            "triggered_by_name": row["triggered_by_name"],
            "config": json.loads(row["config_json"]),
            "status": row["status"],
            "progress": int(row["progress"]),
            "result": result,
            "error": row["error"],
            "created_at": row["created_at"],
            "completed_at": row["completed_at"],
        }

    def list_runs(
        self,
        draft_id: str | None = None,
        strategy_version_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """List recent runs, optionally for one draft."""
        query = "SELECT id FROM backtest_runs"
        conditions = []
        params: list[Any] = []
        if draft_id:
            conditions.append("draft_id = ?")
            params.append(draft_id)
        if strategy_version_id:
            conditions.append("strategy_version_id = ?")
            params.append(strategy_version_id)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY created_at DESC LIMIT 100"
        with self._connect() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [self.get_run(row["id"]) for row in rows]

    def create_approval(
        self,
        run_id: str,
        reviewer: str,
        decision: str,
        comment: str,
        *,
        reviewer_user_id: str | None = None,
        strategy_version_id: str | None = None,
    ) -> dict[str, Any]:
        """Record an explicit review decision for a completed run."""
        if decision not in {"approved", "rejected"}:
            raise ValueError("decision must be approved or rejected")
        approval_id = _new_id("approval")
        now = _now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO approvals
                    (id, run_id, reviewer, decision, comment, created_at,
                     reviewer_user_id, strategy_version_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    approval_id,
                    run_id,
                    reviewer,
                    decision,
                    comment,
                    now,
                    reviewer_user_id,
                    strategy_version_id,
                ),
            )
        return {
            "id": approval_id,
            "run_id": run_id,
            "reviewer": reviewer,
            "decision": decision,
            "comment": comment,
            "created_at": now,
            "reviewer_user_id": reviewer_user_id,
            "strategy_version_id": strategy_version_id,
        }

    def list_approvals(self, run_id: str) -> list[dict[str, Any]]:
        """List the review history for a run."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM approvals WHERE run_id = ? ORDER BY created_at, id",
                (run_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_session(
        self,
        draft_id: str,
        title: str = "策略编辑会话",
        owner_user_id: str | None = None,
        dataset_id: str | None = None,
    ) -> dict[str, Any]:
        """Create an agent conversation bound to a draft."""
        session_id = _new_id("session")
        now = _now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_sessions
                    (id, title, draft_id, created_at, updated_at, owner_user_id,
                     dataset_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, title, draft_id, now, now, owner_user_id, dataset_id),
            )
        return self.get_session(session_id)

    def get_session(self, session_id: str) -> dict[str, Any]:
        """Load an agent session."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM agent_sessions WHERE id = ?", (session_id,)
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown agent session: {session_id}")
        return dict(row)

    def update_session_run(self, session_id: str, run_id: str) -> None:
        """Remember the latest run associated with a conversation."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE agent_sessions SET last_run_id = ?, updated_at = ? WHERE id = ?",
                (run_id, _now(), session_id),
            )

    def append_message(
        self,
        session_id: str,
        role: str,
        content: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append one conversation message."""
        message_id = _new_id("msg")
        now = _now()
        payload_json = _json(payload or {})
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_messages
                    (id, session_id, role, content, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (message_id, session_id, role, content, payload_json, now),
            )
            conn.execute(
                "UPDATE agent_sessions SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )
        return {
            "id": message_id,
            "session_id": session_id,
            "role": role,
            "content": content,
            "payload": payload or {},
            "created_at": now,
        }

    def list_messages(self, session_id: str) -> list[dict[str, Any]]:
        """List messages in chronological order."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM agent_messages
                WHERE session_id = ? ORDER BY created_at, id
                """,
                (session_id,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "session_id": row["session_id"],
                "role": row["role"],
                "content": row["content"],
                "payload": json.loads(row["payload_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]
