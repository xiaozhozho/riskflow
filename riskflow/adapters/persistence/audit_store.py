"""Append-only audit logging for administrative and data actions."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any


class AuditStore:
    """Persist compact, non-secret audit events."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def record(
        self,
        *,
        actor_user_id: str | None,
        action: str,
        entity_type: str,
        entity_id: str,
        details: dict[str, Any] | None = None,
        ip_address: str = "",
    ) -> dict[str, Any]:
        audit_id = f"audit_{uuid.uuid4().hex[:12]}"
        created_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        with sqlite3.connect(self.path, timeout=30) as conn:
            conn.execute(
                """
                INSERT INTO audit_logs
                    (id, actor_user_id, action, entity_type, entity_id,
                     details_json, ip_address, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    actor_user_id,
                    action,
                    entity_type,
                    entity_id,
                    json.dumps(details or {}, ensure_ascii=False, sort_keys=True),
                    ip_address[:100],
                    created_at,
                ),
            )
        return {
            "id": audit_id,
            "actor_user_id": actor_user_id,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "created_at": created_at,
        }
