"""Policy lifecycle and approval value objects."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PolicyStatus(str, Enum):
    """Controlled policy lifecycle states."""

    DRAFT = "draft"
    REVIEW = "review"
    APPROVED = "approved"
    ACTIVE = "active"
    RETIRED = "retired"


@dataclass(frozen=True)
class ApprovalRecord:
    """An explicit reviewer decision linked to a completed run."""

    run_id: str
    reviewer: str
    decision: str
    comment: str = ""
