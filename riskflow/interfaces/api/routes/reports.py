"""Report center routes."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from riskflow.interfaces.api.dependencies import get_context, require_ready_user

router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


class ReportCreateDTO(BaseModel):
    run_id: str
    title: str = Field(min_length=1, max_length=160)
    template: Literal["review", "monthly", "executive"] = "review"
    visibility: Literal["private", "shared"] = "private"
    team_id: str | None = None


class ReportCommentDTO(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class ReportScheduleDTO(BaseModel):
    report_id: str
    name: str = Field(min_length=1, max_length=120)
    cadence: Literal["daily", "weekly", "monthly"] = "monthly"
    recipients: list[str] = Field(default_factory=list, max_length=50)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_report(
    payload: ReportCreateDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.report_center.create(
            user=user,
            run_id=payload.run_id,
            title=payload.title,
            template=payload.template,
            visibility=payload.visibility,
            team_id=payload.team_id,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("")
def list_reports(
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    return {"reports": context.report_center.list(user)}


@router.post("/schedules", status_code=status.HTTP_201_CREATED)
def create_report_schedule(
    payload: ReportScheduleDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.report_center.create_schedule(
            user=user,
            report_id=payload.report_id,
            name=payload.name,
            cadence=payload.cadence,
            recipients=payload.recipients,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/schedules")
def list_report_schedules(
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    return {"schedules": context.report_center.schedules(user)}


@router.get("/{report_id}")
def get_report(
    report_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.report_center.get(user, report_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{report_id}/html", response_class=HTMLResponse)
def report_html(
    report_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> HTMLResponse:
    try:
        return HTMLResponse(context.report_center.html(user, report_id))
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{report_id}/excel")
def report_excel(
    report_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> Response:
    try:
        content = context.report_center.excel(user, report_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{report_id}.xlsx"',
        },
    )


@router.get("/{report_id}/pdf")
def report_pdf(
    report_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> Response:
    try:
        content = context.report_center.pdf(user, report_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{report_id}.pdf"'},
    )


@router.post("/{report_id}/comments", status_code=status.HTTP_201_CREATED)
def add_report_comment(
    report_id: str,
    payload: ReportCommentDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.report_center.add_comment(
            user=user,
            report_id=report_id,
            content=payload.content,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{report_id}/comments")
def list_report_comments(
    report_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return {"comments": context.report_center.comments(user, report_id)}
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
