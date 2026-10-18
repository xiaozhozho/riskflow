"""Strategy lifecycle, version publishing, and sharing service."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from riskflow.adapters.persistence.audit_store import AuditStore
from riskflow.adapters.persistence.strategy_store import StrategyStore
from riskflow.application.access_policy import can_edit, can_view
from riskflow.application.store import AppStore

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


class StrategyService:
    """Create strategy records from exact draft revisions."""

    def __init__(self, store: StrategyStore, drafts: AppStore, audit: AuditStore) -> None:
        self.store = store
        self.drafts = drafts
        self.audit = audit

    def list_strategies(
        self,
        user: dict[str, Any],
        *,
        scope: str = "mine",
    ) -> list[dict[str, Any]]:
        results = []
        for strategy in self.store.list_all():
            if not can_view(user, strategy):
                continue
            if scope == "mine" and strategy["owner"]["id"] != user["id"]:
                continue
            if scope == "shared" and (
                strategy["owner"]["id"] == user["id"] or strategy["visibility"] != "shared"
            ):
                continue
            if scope == "library" and not strategy["in_library"]:
                continue
            results.append(self._present(strategy))
        return results

    def get_strategy(self, user: dict[str, Any], strategy_id: str) -> dict[str, Any]:
        strategy = self.store.get(strategy_id)
        if strategy["deleted_at"] or not can_view(user, strategy):
            raise KeyError(f"Unknown strategy: {strategy_id}")
        return {
            **self._present(strategy),
            "versions": self.store.list_versions(strategy_id),
        }

    def create_from_draft(
        self,
        *,
        user: dict[str, Any],
        draft_id: str,
        revision: int,
        name: str,
        description: str,
        version: str,
        in_library: bool,
        visibility: str,
        team_id: str | None = None,
        ip_address: str = "",
    ) -> dict[str, Any]:
        _validate_version(version)
        _validate_visibility(visibility)
        draft = self.drafts.get_draft(draft_id)
        self._check_draft_access(user, draft)
        if draft.revision != revision:
            raise ValueError(
                f"Draft revision changed: requested {revision}, current {draft.revision}"
            )
        spec = draft.spec.to_dict()
        spec_hash = _spec_hash(spec)
        strategy = self.store.create_with_version(
            owner_user_id=user["id"],
            name=name.strip() or draft.name,
            description=description.strip(),
            in_library=in_library,
            visibility=visibility,
            version=version,
            revision=revision,
            spec=spec,
            spec_hash=spec_hash,
            source_draft_id=draft.id,
            source_revision=draft.revision,
            created_by_user_id=user["id"],
            created_by_name=user["display_name"],
            team_id=team_id,
        )
        self.audit.record(
            actor_user_id=user["id"],
            action="strategy.create",
            entity_type="strategy",
            entity_id=strategy["id"],
            details={"version": version, "in_library": in_library},
            ip_address=ip_address,
        )
        return self._present(strategy)

    def create_version(
        self,
        *,
        user: dict[str, Any],
        strategy_id: str,
        draft_id: str,
        revision: int,
        version: str,
        ip_address: str = "",
    ) -> dict[str, Any]:
        _validate_version(version)
        strategy = self.store.get(strategy_id)
        if strategy["deleted_at"]:
            raise KeyError(f"Unknown strategy: {strategy_id}")
        if not can_edit(user, strategy):
            raise PermissionError("Strategy is read-only")
        draft = self.drafts.get_draft(draft_id)
        self._check_draft_access(user, draft)
        if draft.revision != revision:
            raise ValueError(
                f"Draft revision changed: requested {revision}, current {draft.revision}"
            )
        spec = draft.spec.to_dict()
        version_record = self.store.add_version(
            strategy_id,
            version=version,
            revision=revision,
            spec=spec,
            spec_hash=_spec_hash(spec),
            source_draft_id=draft.id,
            source_revision=draft.revision,
            created_by_user_id=user["id"],
            created_by_name=user["display_name"],
        )
        self.audit.record(
            actor_user_id=user["id"],
            action="strategy.version",
            entity_type="strategy",
            entity_id=strategy_id,
            details={"version": version},
            ip_address=ip_address,
        )
        return version_record

    def update(
        self,
        *,
        user: dict[str, Any],
        strategy_id: str,
        payload: dict[str, Any],
        ip_address: str = "",
    ) -> dict[str, Any]:
        strategy = self.store.get(strategy_id)
        if strategy["deleted_at"]:
            raise KeyError(f"Unknown strategy: {strategy_id}")
        if not can_edit(user, strategy):
            raise PermissionError("Strategy is read-only")
        if payload.get("visibility") is not None:
            _validate_visibility(payload["visibility"])
        updated = self.store.update(strategy_id, **payload)
        self.audit.record(
            actor_user_id=user["id"],
            action="strategy.update",
            entity_type="strategy",
            entity_id=strategy_id,
            details={
                "in_library": payload.get("in_library"),
                "visibility": payload.get("visibility"),
            },
            ip_address=ip_address,
        )
        return self._present(updated)

    def delete(
        self,
        *,
        user: dict[str, Any],
        strategy_id: str,
        ip_address: str = "",
    ) -> dict[str, Any]:
        strategy = self.store.get(strategy_id)
        if not can_edit(user, strategy):
            raise PermissionError("Strategy is read-only")
        deleted = self.store.soft_delete(strategy_id)
        self.audit.record(
            actor_user_id=user["id"],
            action="strategy.delete",
            entity_type="strategy",
            entity_id=strategy_id,
            ip_address=ip_address,
        )
        return self._present(deleted)

    def _present(self, strategy: dict[str, Any]) -> dict[str, Any]:
        current_version = None
        if strategy.get("current_version_id"):
            current_version = self.store.get_version(strategy["current_version_id"])
        return {
            **strategy,
            "current_version": current_version,
        }

    def _check_draft_access(self, user: dict[str, Any], draft: Any) -> None:
        if user["role"] != "admin" and draft.owner_user_id != user["id"]:
            raise PermissionError("Policy draft is read-only")


def _spec_hash(spec: dict[str, Any]) -> str:
    canonical = json.dumps(
        spec,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_version(version: str) -> None:
    if not SEMVER.fullmatch(version):
        raise ValueError("version must use MAJOR.MINOR.PATCH")


def _validate_visibility(visibility: str) -> None:
    if visibility not in {"private", "shared"}:
        raise ValueError("visibility must be private or shared")
