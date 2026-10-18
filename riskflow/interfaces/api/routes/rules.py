"""Rule-library routes and draft insertion."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, model_validator

from riskflow.domain.policy import normalize_node_type
from riskflow.interfaces.api.dependencies import get_context, require_ready_user

router = APIRouter(prefix="/api/v1/rules", tags=["rules"])
draft_router = APIRouter(prefix="/api/v1/policy-drafts", tags=["rules"])


class RuleCreateDTO(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="通用", max_length=60)
    node_type: Literal["accept", "block", "manual", "branch"] = "block"
    condition: dict[str, Any] = Field(default_factory=dict)
    expr: str | None = None
    reason_code: str = Field(default="", max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=20)
    visibility: Literal["private", "shared"] = "private"
    team_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_type(cls, value: Any) -> Any:
        """Accept legacy action payloads while exposing one node type field."""
        if not isinstance(value, dict):
            return value
        payload = dict(value)
        try:
            payload["node_type"] = normalize_node_type(
                payload.get("node_type"),
                payload.get("action", payload.get("type")),
            ).value
        except ValueError:
            return payload
        payload.pop("action", None)
        payload.pop("type", None)
        return payload


class RuleUpdateDTO(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    category: str | None = Field(default=None, max_length=60)
    node_type: Literal["accept", "block", "manual", "branch"] | None = None
    condition: dict[str, Any] | None = None
    expr: str | None = None
    reason_code: str | None = Field(default=None, max_length=100)
    tags: list[str] | None = Field(default=None, max_length=20)
    visibility: Literal["private", "shared"] | None = None
    team_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_type(cls, value: Any) -> Any:
        """Accept legacy action payloads while exposing one node type field."""
        if not isinstance(value, dict):
            return value
        payload = dict(value)
        if "action" not in payload and "type" not in payload:
            return payload
        try:
            payload["node_type"] = normalize_node_type(
                payload.get("node_type"),
                payload.get("action", payload.get("type")),
            ).value
        except ValueError:
            return payload
        payload.pop("action", None)
        payload.pop("type", None)
        return payload


class InsertRuleDTO(BaseModel):
    rule_id: str
    parent_id: str | None = None
    order: int = 0


class RuleImpactDTO(BaseModel):
    dataset_id: str
    split: Literal["all", "train", "valid", "oot"] = "oot"
    min_sample: int = 30
    draft_id: str | None = None


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


@router.get("")
def list_rules(
    scope: Literal["mine", "shared"] = "mine",
    q: str = "",
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    return {"rules": context.rules.list_rules(user, scope=scope, query=q)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: RuleCreateDTO,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.rules.create(
            user=user,
            payload=payload.model_dump(),
            ip_address=_ip(request),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{rule_id}")
def get_rule(
    rule_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.rules.get_visible(user, rule_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{rule_id}/impact")
def rule_impact(
    rule_id: str,
    payload: RuleImpactDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.rule_impact.analyze(
            user=user,
            rule_id=rule_id,
            dataset_id=payload.dataset_id,
            split=payload.split,
            min_sample=payload.min_sample,
            draft_id=payload.draft_id,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.patch("/{rule_id}")
def update_rule(
    rule_id: str,
    payload: RuleUpdateDTO,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.rules.update(
            user=user,
            rule_id=rule_id,
            payload=payload.model_dump(exclude_unset=True),
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.delete("/{rule_id}")
def delete_rule(
    rule_id: str,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.rules.delete(
            user=user,
            rule_id=rule_id,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


@draft_router.post("/{draft_id}/rules/from-library")
def insert_rule(
    draft_id: str,
    payload: InsertRuleDTO,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.rules.insert_into_draft(
            user=user,
            draft_id=draft_id,
            rule_id=payload.rule_id,
            parent_id=payload.parent_id,
            order=payload.order,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
