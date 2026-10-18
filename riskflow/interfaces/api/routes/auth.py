"""Authentication routes."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from riskflow.interfaces.api.dependencies import get_context, require_user
from riskflow.security.sessions import SESSION_COOKIE, SESSION_TTL_HOURS

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginDTO(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordDTO(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


@router.post("/login")
def login(
    payload: LoginDTO,
    request: Request,
    response: Response,
    context: Any = Depends(get_context),
) -> dict[str, Any]:
    try:
        result = context.auth.login(
            payload.username,
            payload.password,
            request.headers.get("user-agent", ""),
            request.client.host if request.client else "",
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
        ) from error
    response.set_cookie(
        SESSION_COOKIE,
        result["token"],
        max_age=SESSION_TTL_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=os.getenv("RISKFLOW_SECURE_COOKIES", "0") == "1",
        path="/",
    )
    return {"user": result["user"], "expires_at": result["expires_at"]}


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    context: Any = Depends(get_context),
) -> dict[str, bool]:
    token = request.cookies.get(SESSION_COOKIE, "")
    context.auth.logout(token)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    return user


@router.post("/change-password")
def change_password(
    payload: ChangePasswordDTO,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    try:
        return context.auth.change_password(
            user["id"],
            payload.current_password,
            payload.new_password,
            current_token=request.cookies.get(SESSION_COOKIE),
        )
    except ValueError as error:
        status_code = (
            status.HTTP_400_BAD_REQUEST
            if "Current password" in str(error)
            else status.HTTP_422_UNPROCESSABLE_ENTITY
        )
        raise HTTPException(status_code=status_code, detail=str(error)) from error
