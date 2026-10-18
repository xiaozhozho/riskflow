"""Team administration routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from riskflow.interfaces.api.dependencies import get_context, require_ready_user

router = APIRouter(prefix="/api/v1/teams", tags=["teams"])


class TeamCreateDTO(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)


class TeamMemberDTO(BaseModel):
    user_id: str


@router.get("")
def list_teams(
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    return {"teams": context.teams.list(user)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_team(
    payload: TeamCreateDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.teams.create(
            user=user,
            name=payload.name,
            description=payload.description,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{team_id}")
def get_team(
    team_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.teams.get(user, team_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


@router.post("/{team_id}/members")
def add_member(
    team_id: str,
    payload: TeamMemberDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.teams.add_member(
            user=user,
            team_id=team_id,
            member_user_id=payload.user_id,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


@router.delete("/{team_id}/members/{user_id}")
def remove_member(
    team_id: str,
    user_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.teams.remove_member(
            user=user,
            team_id=team_id,
            member_user_id=user_id,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
