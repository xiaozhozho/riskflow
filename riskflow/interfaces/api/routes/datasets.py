"""Dataset management routes."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

from riskflow.interfaces.api.dependencies import get_context, require_ready_user

router = APIRouter(prefix="/api/v1/datasets", tags=["datasets"])


class DatasetUpdateDTO(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    visibility: Literal["private", "shared"] | None = None
    source_name: str | None = Field(default=None, max_length=200)
    label_spec: dict[str, Any] | None = None
    field_mapping: dict[str, str] | None = None
    sensitive_columns: list[str] | None = None
    confirm_contract: bool = False
    team_id: str | None = None


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


@router.get("")
def list_datasets(
    scope: Literal["mine", "shared"] = "mine",
    format_name: Literal["sqlite", "csv", "pickle", "excel"] | None = None,
    status_filter: Literal["processing", "ready", "error"] | None = None,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    return {
        "datasets": context.datasets.list_datasets(
            user,
            scope=scope,
            format_name=format_name,
            status=status_filter,
        )
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def upload_dataset(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(default=""),
    visibility: Literal["private", "shared"] = Form(default="private"),
    source_name: str = Form(default=""),
    field_mapping: str = Form(default=""),
    label_spec: str = Form(default=""),
    sensitive_columns: str = Form(default=""),
    team_id: str = Form(default=""),
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.datasets.upload(
            user=user,
            filename=file.filename or "upload",
            stream=file.file,
            name=name,
            visibility=visibility,
            source_name=source_name,
            field_mapping=_json_object(field_mapping, "field_mapping"),
            label_spec=_json_object(label_spec, "label_spec"),
            sensitive_columns=_json_list(sensitive_columns, "sensitive_columns"),
            team_id=team_id or None,
            ip_address=_ip(request),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{dataset_id}")
def get_dataset(
    dataset_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        _, record = context.datasets.get(user, dataset_id)
        return record
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.patch("/{dataset_id}")
def update_dataset(
    dataset_id: str,
    payload: DatasetUpdateDTO,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.datasets.update(
            user=user,
            dataset_id=dataset_id,
            name=payload.name,
            visibility=payload.visibility,
            source_name=payload.source_name,
            label_spec=payload.label_spec,
            field_mapping=payload.field_mapping,
            sensitive_columns=payload.sensitive_columns,
            confirm_contract=payload.confirm_contract,
            team_id=payload.team_id,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.delete("/{dataset_id}")
def delete_dataset(
    dataset_id: str,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.datasets.delete(
            user=user,
            dataset_id=dataset_id,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


@router.get("/{dataset_id}/preview")
def preview_dataset(
    dataset_id: str,
    limit: int = 20,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.datasets.preview(user, dataset_id, limit)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{dataset_id}/fields")
def dataset_fields(
    dataset_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return {"fields": context.datasets.fields(user, dataset_id)}
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{dataset_id}/quality")
def dataset_quality(
    dataset_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.datasets.quality(user, dataset_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


def _json_object(raw: str, field: str) -> dict[str, Any] | None:
    if not raw.strip():
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f"{field} 必须是 JSON 对象") from error
    if not isinstance(value, dict):
        raise ValueError(f"{field} 必须是 JSON 对象")
    return value


def _json_list(raw: str, field: str) -> list[str] | None:
    if not raw.strip():
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f"{field} 必须是 JSON 数组") from error
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{field} 必须是字符串数组")
    return value
