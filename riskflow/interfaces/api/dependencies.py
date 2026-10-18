"""FastAPI authentication dependencies."""

from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException, Request, status

from riskflow.security.sessions import SESSION_COOKIE


def get_context(request: Request) -> Any:
    return request.app.state.context


def get_session_token(request: Request) -> str:
    token = request.cookies.get(SESSION_COOKIE, "")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Cookie"},
        )
    return token


def require_user(
    request: Request,
    token: str = Depends(get_session_token),
) -> dict[str, Any]:
    user = getattr(request.state, "current_user", None)
    if user is None:
        user = request.app.state.context.auth.resolve(token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
            headers={"WWW-Authenticate": "Cookie"},
        )
    request.state.session_token = token
    return user


def require_ready_user(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    if user["must_change_password"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="PASSWORD_CHANGE_REQUIRED",
        )
    return user


def require_admin(user: dict[str, Any] = Depends(require_ready_user)) -> dict[str, Any]:
    if user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role required",
        )
    return user


def resolve_request_user(request: Request) -> dict[str, Any] | None:
    """Resolve a session user without raising for middleware use."""
    token = request.cookies.get(SESSION_COOKIE, "")
    if not token:
        return None
    user = request.app.state.context.auth.resolve(token)
    if user is not None:
        request.state.current_user = user
        request.state.session_token = token
    return user
