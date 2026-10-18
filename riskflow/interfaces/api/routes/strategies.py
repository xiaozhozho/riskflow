"""Strategy management routes."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from riskflow.application.access_policy import can_view
from riskflow.interfaces.api.dependencies import get_context, require_ready_user

router = APIRouter(prefix="/api/v1/strategies", tags=["strategies"])


class StrategyCreateDTO(BaseModel):
    draft_id: str
    revision: int
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    version: str = Field(min_length=5, max_length=30)
    in_library: bool = False
    visibility: Literal["private", "shared"] = "private"
    team_id: str | None = None


class StrategyVersionCreateDTO(BaseModel):
    draft_id: str
    revision: int
    version: str = Field(min_length=5, max_length=30)


class StrategyUpdateDTO(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    in_library: bool | None = None
    visibility: Literal["private", "shared"] | None = None
    team_id: str | None = None


class StrategyBacktestDTO(BaseModel):
    dataset_id: str
    split: Literal["all", "train", "valid", "oot"] = "all"
    manual_resolution: Literal["separate", "approve", "reject"] = "separate"
    min_sample: int = 30


class StrategyCompareDTO(BaseModel):
    base_version_id: str
    candidate_version_id: str
    dataset_id: str
    split: Literal["all", "train", "valid", "oot"] = "oot"
    manual_resolution: Literal["separate", "approve", "reject"] = "separate"
    min_sample: int = 30


class StrategyAnalyticsDTO(BaseModel):
    dataset_id: str
    split: Literal["all", "train", "valid", "oot"] = "oot"
    segment_columns: list[str] = Field(default_factory=list)
    score_columns: list[str] = Field(default_factory=list)
    min_sample: int = 30
    economics: dict[str, float] | None = None


class BatchBacktestTargetDTO(BaseModel):
    dataset_id: str
    split: Literal["all", "train", "valid", "oot"] = "all"
    manual_resolution: Literal["separate", "approve", "reject"] = "separate"
    min_sample: int = 30


class StrategyBatchBacktestDTO(BaseModel):
    targets: list[BatchBacktestTargetDTO] = Field(min_length=1, max_length=20)


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


@router.get("")
def list_strategies(
    scope: Literal["mine", "library", "shared"] = "mine",
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    strategies = context.strategies.list_strategies(user, scope=scope)
    for strategy in strategies:
        strategy["latest_run"] = _latest_run(context, strategy["id"])
    return {"strategies": strategies}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_strategy(
    payload: StrategyCreateDTO,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.strategies.create_from_draft(
            user=user,
            draft_id=payload.draft_id,
            revision=payload.revision,
            name=payload.name,
            description=payload.description,
            version=payload.version,
            in_library=payload.in_library,
            visibility=payload.visibility,
            team_id=payload.team_id,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{strategy_id}")
def get_strategy(
    strategy_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.strategies.get_strategy(user, strategy_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.patch("/{strategy_id}")
def update_strategy(
    strategy_id: str,
    payload: StrategyUpdateDTO,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.strategies.update(
            user=user,
            strategy_id=strategy_id,
            payload=payload.model_dump(exclude_unset=True),
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.delete("/{strategy_id}")
def delete_strategy(
    strategy_id: str,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.strategies.delete(
            user=user,
            strategy_id=strategy_id,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error


@router.post("/{strategy_id}/versions", status_code=status.HTTP_201_CREATED)
def create_version(
    strategy_id: str,
    payload: StrategyVersionCreateDTO,
    request: Request,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.strategies.create_version(
            user=user,
            strategy_id=strategy_id,
            draft_id=payload.draft_id,
            revision=payload.revision,
            version=payload.version,
            ip_address=_ip(request),
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/{strategy_id}/versions")
def list_versions(
    strategy_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        strategy = context.strategy_store.get(strategy_id)
        if strategy["deleted_at"] or not can_view(user, strategy):
            raise KeyError(f"Unknown strategy: {strategy_id}")
        return {"versions": context.strategy_store.list_versions(strategy_id)}
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{strategy_id}/backtests", status_code=status.HTTP_202_ACCEPTED)
def start_strategy_backtest(
    strategy_id: str,
    payload: StrategyBacktestDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        strategy = context.strategy_store.get(strategy_id)
        if strategy["deleted_at"] or not can_view(user, strategy):
            raise KeyError(f"Unknown strategy: {strategy_id}")
        if not strategy.get("current_version_id"):
            raise ValueError("Strategy has no current version")
        version = context.strategy_store.get_version(strategy["current_version_id"])
        context.dataset_registry.reader_for_user(user, payload.dataset_id)
        return context.backtests.submit_spec(
            spec=version["spec"],
            source_draft_id=version["source_draft_id"],
            source_revision=int(version["source_revision"]),
            dataset_id=payload.dataset_id,
            owner_user_id=user["id"],
            triggered_by_name=user["display_name"],
            strategy_version_id=version["id"],
            config={
                "split": payload.split,
                "manual_resolution": payload.manual_resolution,
                "min_sample": payload.min_sample,
            },
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post(
    "/{strategy_id}/batch-backtests",
    status_code=status.HTTP_202_ACCEPTED,
)
def start_strategy_batch_backtests(
    strategy_id: str,
    payload: StrategyBatchBacktestDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        strategy = context.strategy_store.get(strategy_id)
        if strategy["deleted_at"] or not can_view(user, strategy):
            raise KeyError(f"Unknown strategy: {strategy_id}")
        version = context.strategy_store.get_version(strategy["current_version_id"])
        runs = []
        for target in payload.targets:
            context.dataset_registry.reader_for_user(user, target.dataset_id)
            runs.append(
                context.backtests.submit_spec(
                    spec=version["spec"],
                    source_draft_id=version["source_draft_id"],
                    source_revision=int(version["source_revision"]),
                    dataset_id=target.dataset_id,
                    owner_user_id=user["id"],
                    triggered_by_name=user["display_name"],
                    strategy_version_id=version["id"],
                    config={
                        "split": target.split,
                        "manual_resolution": target.manual_resolution,
                        "min_sample": target.min_sample,
                    },
                )
            )
        return {"runs": runs}
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/{strategy_id}/runs")
def strategy_runs(
    strategy_id: str,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        strategy = context.strategy_store.get(strategy_id)
        if strategy["deleted_at"] or not can_view(user, strategy):
            raise KeyError(f"Unknown strategy: {strategy_id}")
        return {"runs": context.backtests.list_strategy_runs(strategy_id)}
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{strategy_id}/compare")
def compare_strategy_versions(
    strategy_id: str,
    payload: StrategyCompareDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.comparison.compare(
            user=user,
            strategy_id=strategy_id,
            base_version_id=payload.base_version_id,
            candidate_version_id=payload.candidate_version_id,
            dataset_id=payload.dataset_id,
            split=payload.split,
            manual_resolution=payload.manual_resolution,
            min_sample=payload.min_sample,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/{strategy_id}/versions/{version_id}/analytics")
def strategy_version_analytics(
    strategy_id: str,
    version_id: str,
    payload: StrategyAnalyticsDTO,
    context: Any = Depends(get_context),
    user: dict[str, Any] = Depends(require_ready_user),
) -> dict[str, Any]:
    try:
        return context.analytics.analyze(
            user=user,
            strategy_id=strategy_id,
            version_id=version_id,
            dataset_id=payload.dataset_id,
            split=payload.split,
            segment_columns=payload.segment_columns,
            score_columns=payload.score_columns,
            min_sample=payload.min_sample,
            economics=payload.economics,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


def _latest_run(context: Any, strategy_id: str) -> dict[str, Any] | None:
    run = context.backtests.latest_run_for_strategy(strategy_id)
    if run is None:
        return None
    try:
        dataset = context.dataset_store.get(run["dataset_id"])
        run["dataset_name"] = dataset["name"]
        run["dataset_format"] = dataset["format"]
    except KeyError:
        run["dataset_name"] = ""
        run["dataset_format"] = ""
    return run
