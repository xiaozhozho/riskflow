"""Administrator-only user management routes."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from riskflow.application.user_service import UserConflict
from riskflow.interfaces.api.dependencies import get_context, require_admin

router = APIRouter(prefix="/api/v1/users", tags=["users"])


class UserCreateDTO(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    display_name: str = Field(min_length=1, max_length=100)
    role: Literal["admin", "business"] = "business"
    can_review: bool = False
    can_view_sensitive: bool = False
    temporary_password: str = Field(min_length=1, max_length=200)


class UserUpdateDTO(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    role: Literal["admin", "business"] | None = None
    status: Literal["active", "disabled"] | None = None
    can_review: bool | None = None
    can_view_sensitive: bool | None = None


class ResetPasswordDTO(BaseModel):
    new_password: str = Field(min_length=1, max_length=200)


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


@router.get("")
def list_users(
    context: Any = Depends(get_context),
    _: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    return {"users": context.users.list_users()}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateDTO,
    request: Request,
    context: Any = Depends(get_context),
    actor: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    try:
        return context.users.create_user(
            actor=actor,
            username=payload.username,
            display_name=payload.display_name,
            role=payload.role,
            can_review=payload.can_review,
            can_view_sensitive=payload.can_view_sensitive,
            temporary_password=payload.temporary_password,
            ip_address=_ip(request),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.patch("/{user_id}")
def update_user(
    user_id: str,
    payload: UserUpdateDTO,
    request: Request,
    context: Any = Depends(get_context),
    actor: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    try:
        return context.users.update_user(
            actor=actor,
            user_id=user_id,
            display_name=payload.display_name,
            role=payload.role,
            status=payload.status,
            can_review=payload.can_review,
            can_view_sensitive=payload.can_view_sensitive,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except UserConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/{user_id}/reset-password")
def reset_password(
    user_id: str,
    payload: ResetPasswordDTO,
    request: Request,
    context: Any = Depends(get_context),
    actor: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    try:
        return context.users.reset_password(
            actor=actor,
            user_id=user_id,
            new_password=payload.new_password,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except UserConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.delete("/{user_id}")
def delete_user(
    user_id: str,
    request: Request,
    context: Any = Depends(get_context),
    actor: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    try:
        return context.users.delete_user(
            actor=actor,
            user_id=user_id,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except UserConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
