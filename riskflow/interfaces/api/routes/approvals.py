"""Independent strategy-version review routes."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from riskflow.application.governance_service import ReviewConflict, ReviewPermissionError
from riskflow.interfaces.api.dependencies import get_context, require_ready_user

router = APIRouter(prefix="/api/v1", tags=["approvals"])


class VersionDecisionDTO(BaseModel):
    """Reviewer decision for one immutable strategy version."""

    decision: Literal["approved", "rejected"]
    comment: str = Field(default="", max_length=2000)


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


@router.get("/approvals/inbox")
def review_inbox(
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return {"items": context.governance.list_inbox(user)}
    except ReviewPermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


@router.post("/strategies/{strategy_id}/versions/{version_id}/submit-review")
def submit_version_review(
    strategy_id: str,
    version_id: str,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.governance.submit_review(
            user=user,
            strategy_id=strategy_id,
            version_id=version_id,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ReviewPermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except (ReviewConflict, ValueError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/strategies/{strategy_id}/versions/{version_id}/approve")
def decide_version_review(
    strategy_id: str,
    version_id: str,
    payload: VersionDecisionDTO,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.governance.decide(
            user=user,
            strategy_id=strategy_id,
            version_id=version_id,
            decision=payload.decision,
            comment=payload.comment,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ReviewPermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except (ReviewConflict, ValueError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/strategies/{strategy_id}/versions/{version_id}/approvals")
def version_approval_history(
    strategy_id: str,
    version_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        approvals = context.governance.list_approvals(
            user=user,
            strategy_id=strategy_id,
            version_id=version_id,
        )
        return {"approvals": approvals}
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
