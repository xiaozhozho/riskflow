"""Independent review workflow for immutable strategy versions."""

from __future__ import annotations

from typing import Any

from riskflow.adapters.persistence.audit_store import AuditStore
from riskflow.adapters.persistence.strategy_store import StrategyStore
from riskflow.application.access_policy import can_edit, can_view
from riskflow.application.backtest_service import BacktestService


class ReviewConflict(RuntimeError):
    """Raised when a strategy version is not eligible for review."""


class ReviewPermissionError(PermissionError):
    """Raised when a user lacks review or submission permission."""


class GovernanceService:
    """Submit, review, and inspect immutable strategy versions."""

    def __init__(
        self,
        strategies: StrategyStore,
        backtests: BacktestService,
        audit: AuditStore,
    ) -> None:
        self.strategies = strategies
        self.backtests = backtests
        self.audit = audit

    def submit_review(
        self,
        *,
        user: dict[str, Any],
        strategy_id: str,
        version_id: str,
        ip_address: str = "",
    ) -> dict[str, Any]:
        """Submit a version after an exact completed run exists."""
        strategy = self.strategies.get(strategy_id)
        if strategy["deleted_at"]:
            raise KeyError(f"Unknown strategy: {strategy_id}")
        if not can_edit(user, strategy):
            raise ReviewPermissionError("Strategy is read-only")
        version = self.strategies.get_version(version_id)
        if version["strategy_id"] != strategy_id:
            raise KeyError(f"Unknown strategy version: {version_id}")
        completed = any(
            run["status"] == "COMPLETED"
            for run in self.backtests.list_strategy_runs(strategy_id)
            if run.get("strategy_version_id") == version_id
        )
        if not completed:
            raise ReviewConflict("提交审批前必须完成该版本的回测")
        submitted = self.strategies.submit_for_review(
            strategy_id=strategy_id,
            version_id=version_id,
            submitted_by_user_id=user["id"],
        )
        self.audit.record(
            actor_user_id=user["id"],
            action="strategy.submit_review",
            entity_type="strategy_version",
            entity_id=version_id,
            details={"strategy_id": strategy_id},
            ip_address=ip_address,
        )
        return submitted

    def list_inbox(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        """Return pending versions the current reviewer may decide."""
        if not _can_review(user):
            raise ReviewPermissionError("Review permission is required")
        items = []
        for item in self.strategies.list_pending_reviews():
            strategy = self.strategies.get(item["strategy"]["id"])
            if not can_view(user, strategy):
                continue
            if item["version"]["created_by_user_id"] == user["id"]:
                continue
            items.append(item)
        return items

    def decide(
        self,
        *,
        user: dict[str, Any],
        strategy_id: str,
        version_id: str,
        decision: str,
        comment: str,
        ip_address: str = "",
    ) -> dict[str, Any]:
        """Approve or reject a version as an independent reviewer."""
        if not _can_review(user):
            raise ReviewPermissionError("Review permission is required")
        strategy = self.strategies.get(strategy_id)
        if strategy["deleted_at"] or not can_view(user, strategy):
            raise KeyError(f"Unknown strategy: {strategy_id}")
        version = self.strategies.get_version(version_id)
        if version["strategy_id"] != strategy_id:
            raise KeyError(f"Unknown strategy version: {version_id}")
        if version["created_by_user_id"] == user["id"]:
            raise ReviewConflict("策略创建者不能审批自己的版本")
        if version["review_status"] != "pending_review":
            raise ReviewConflict("该版本当前不在待审批状态")
        reviewed = self.strategies.review_version(
            strategy_id=strategy_id,
            version_id=version_id,
            reviewer_user_id=user["id"],
            reviewer_name=user["display_name"],
            decision=decision,
            comment=comment,
        )
        if decision == "approved":
            reviewed["approved_by"] = {
                "id": user["id"],
                "display_name": user["display_name"],
            }
        self.audit.record(
            actor_user_id=user["id"],
            action=f"strategy.review_{decision}",
            entity_type="strategy_version",
            entity_id=version_id,
            details={
                "strategy_id": strategy_id,
                "comment": comment.strip(),
                "version_hash": version["spec_hash"],
            },
            ip_address=ip_address,
        )
        return reviewed

    def list_approvals(
        self,
        *,
        user: dict[str, Any],
        strategy_id: str,
        version_id: str,
    ) -> list[dict[str, Any]]:
        strategy = self.strategies.get(strategy_id)
        if strategy["deleted_at"] or not can_view(user, strategy):
            raise KeyError(f"Unknown strategy: {strategy_id}")
        version = self.strategies.get_version(version_id)
        if version["strategy_id"] != strategy_id:
            raise KeyError(f"Unknown strategy version: {version_id}")
        return self.strategies.list_version_approvals(version_id)


def _can_review(user: dict[str, Any]) -> bool:
    return user["role"] == "admin" or bool(user.get("can_review"))
