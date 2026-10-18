"""FastAPI API and static web workbench."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from riskflow.adapters.data.sqlite_sample import SqliteSampleService
from riskflow.adapters.persistence.audit_store import AuditStore
from riskflow.adapters.persistence.dataset_store import DatasetStore
from riskflow.adapters.persistence.identity_store import IdentityStore
from riskflow.adapters.persistence.report_store import ReportStore
from riskflow.adapters.persistence.rule_store import RuleStore
from riskflow.adapters.persistence.sqlite_store import SqliteAppStore
from riskflow.adapters.persistence.strategy_store import StrategyStore
from riskflow.adapters.persistence.team_store import TeamStore
from riskflow.agent import AgentService
from riskflow.agent.llm import OpenAICompatiblePlanner
from riskflow.application.access_policy import can_view
from riskflow.application.analytics_service import AnalyticsService
from riskflow.application.auth_service import AuthService
from riskflow.application.backtest_service import BacktestService
from riskflow.application.comparison_service import ComparisonService
from riskflow.application.dataset_registry import DatasetRegistry
from riskflow.application.dataset_service import DatasetService
from riskflow.application.governance_service import GovernanceService
from riskflow.application.report_center_service import ReportCenterService
from riskflow.application.report_service import build_report_html
from riskflow.application.rule_impact_service import RuleImpactService
from riskflow.application.rule_service import RuleService
from riskflow.application.store import RevisionConflict
from riskflow.application.strategy_service import StrategyService
from riskflow.application.team_service import TeamService
from riskflow.application.user_service import UserService
from riskflow.domain.policy import PolicySpec, normalize_node_type
from riskflow.engine.compiler import compile_policy
from riskflow.interfaces.api.dependencies import (
    require_admin,
    require_ready_user,
    resolve_request_user,
)
from riskflow.interfaces.api.routes.approvals import router as approvals_router
from riskflow.interfaces.api.routes.auth import router as auth_router
from riskflow.interfaces.api.routes.datasets import router as datasets_router
from riskflow.interfaces.api.routes.reports import router as reports_router
from riskflow.interfaces.api.routes.rules import draft_router as rules_draft_router
from riskflow.interfaces.api.routes.rules import router as rules_router
from riskflow.interfaces.api.routes.strategies import router as strategies_router
from riskflow.interfaces.api.routes.teams import router as teams_router
from riskflow.interfaces.api.routes.users import router as users_router
from riskflow.worker import BacktestWorker

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_APP_DB = PROJECT_ROOT / "data" / "riskflow_app.db"
DEFAULT_SAMPLE_DB = PROJECT_ROOT / "data" / "risk_test_wide.db"
WEB_DIR = PROJECT_ROOT / "web"
WEB_DIST = WEB_DIR / "dist"


class RuleNodeDTO(BaseModel):
    """Editable rule node contract."""

    id: str
    parent_id: str | None = None
    next_id: str | None = None
    order: int = 0
    node_type: Literal["accept", "block", "manual", "branch"] = "block"
    tag: str = ""
    condition: dict[str, Any] = Field(default_factory=dict)
    expr: str | None = None
    reason_code: str = ""
    owner: str = ""
    note: str = ""

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_type(cls, value: Any) -> Any:
        """Map legacy action/node_type pairs to one canonical node type."""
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


class DraftUpdateDTO(BaseModel):
    """Draft update with optimistic concurrency."""

    revision: int
    name: str
    version: str
    nodes: list[RuleNodeDTO]
    min_sample: int = 30


class DraftCreateDTO(BaseModel):
    """Create a blank or explicitly specified draft."""

    name: str = "新策略"
    version: str = "0.1.0"
    nodes: list[RuleNodeDTO] = Field(default_factory=list)
    min_sample: int = 30


class BacktestRequestDTO(BaseModel):
    """Request a deterministic policy backtest."""

    draft_id: str
    revision: int
    sample_id: str = "risk_test_wide"
    split: Literal["all", "train", "valid", "oot"] = "all"
    manual_resolution: Literal["separate", "approve", "reject"] = "separate"
    min_sample: int = 30


class MessageDTO(BaseModel):
    """One agent chat message."""

    content: str


class ProposalApplyDTO(BaseModel):
    """Apply a proposal explicitly."""

    run_after: bool = False


class ApprovalDTO(BaseModel):
    """Explicit review decision for a completed backtest."""

    reviewer: str = ""
    decision: Literal["approved", "rejected"] = "approved"
    comment: str = ""


class SessionCreateDTO(BaseModel):
    """Create an agent session."""

    draft_id: str | None = None
    dataset_id: str | None = None


class AppContext:
    """Shared application dependencies."""

    def __init__(self, app_db: str | Path, sample_db: str | Path) -> None:
        self.store = SqliteAppStore(app_db)
        self.identity = IdentityStore(app_db)
        self.team_store = TeamStore(app_db)
        self.teams = TeamService(self.team_store, self.identity)
        self.auth = AuthService(self.identity)
        self.audit = AuditStore(app_db)
        self.users = UserService(self.identity, self.audit)
        self.users.ensure_admin()
        admin_user = next(
            user
            for user in self.identity.list_users()
            if user["role"] == "admin" and user["status"] == "active"
        )
        self.store.assign_ownerless_resources(admin_user["id"])
        self.samples = SqliteSampleService(sample_db)
        self.dataset_store = DatasetStore(app_db)
        self.report_store = ReportStore(app_db)
        self.datasets = DatasetService(
            self.dataset_store,
            self.audit,
            Path(app_db).resolve().parent / "uploads",
        )
        self.datasets.ensure_seed(admin_user["id"], self.samples)
        self.dataset_registry = DatasetRegistry(self.dataset_store)
        self.rule_store = RuleStore(app_db)
        self.rules = RuleService(self.rule_store, self.store, self.audit)
        self.rule_impact = RuleImpactService(self.rule_store, self.store, self.dataset_registry)
        self.strategy_store = StrategyStore(app_db)
        self.strategies = StrategyService(self.strategy_store, self.store, self.audit)
        self.comparison = ComparisonService(self.strategy_store, self.dataset_registry)
        self.analytics = AnalyticsService(self.strategy_store, self.dataset_registry)
        self.report_center = ReportCenterService(
            self.report_store,
            self.store,
            self.strategy_store,
            self.dataset_store,
        )
        self.worker = BacktestWorker()
        self.backtests = BacktestService(
            self.store,
            self.dataset_registry,
            self.worker,
            self.strategy_store,
        )
        self.backtests.recover_pending()
        self.governance = GovernanceService(
            self.strategy_store,
            self.backtests,
            self.audit,
        )
        self.agent = AgentService(
            self.store,
            self.samples,
            self.backtests,
            planner=OpenAICompatiblePlanner.from_env(),
            datasets=self.dataset_registry,
        )


def _draft_spec(payload: DraftCreateDTO | DraftUpdateDTO) -> PolicySpec:
    """Convert API DTO to the domain policy spec."""
    return PolicySpec.from_dict(
        {
            "name": payload.name,
            "version": payload.version,
            "min_sample": payload.min_sample,
            "nodes": [node.model_dump() for node in payload.nodes],
        }
    )


def _field_names(ctx: AppContext) -> list[str]:
    """Return all selectable sample field names."""
    return [item["name"] for item in ctx.samples.fields()]


def _draft_for_user(ctx: AppContext, user: dict[str, Any], draft_id: str):
    draft = ctx.store.get_draft(draft_id)
    if user["role"] != "admin" and draft.owner_user_id != user["id"]:
        raise HTTPException(status_code=404, detail=f"Unknown policy draft: {draft_id}")
    return draft


def _run_for_user(ctx: AppContext, user: dict[str, Any], run_id: str) -> dict[str, Any]:
    run = ctx.store.get_run(run_id)
    if user["role"] == "admin" or run.get("owner_user_id") == user["id"]:
        return run
    if run.get("strategy_version_id"):
        version = ctx.strategy_store.get_version(run["strategy_version_id"])
        strategy = ctx.strategy_store.get(version["strategy_id"])
        if can_view(user, strategy):
            return run
    if run.get("dataset_id"):
        dataset = ctx.dataset_store.get(run["dataset_id"])
        if can_view(user, dataset):
            return run
    raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")


def _session_for_user(ctx: AppContext, user: dict[str, Any], session_id: str):
    session = ctx.store.get_session(session_id)
    if user["role"] != "admin" and session.get("owner_user_id") != user["id"]:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown agent session: {session_id}",
        )
    return session


def create_app(
    app_db: str | Path = DEFAULT_APP_DB,
    sample_db: str | Path = DEFAULT_SAMPLE_DB,
) -> FastAPI:
    """Create the web application with injectable local persistence paths."""
    context = AppContext(app_db, sample_db)
    app = FastAPI(
        title="RiskFlow Strategy Workbench",
        version="0.1.0",
        description="Policy editing, deterministic backtesting, and agent proposals.",
    )
    app.state.context = context
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def enforce_business_authentication(request, call_next):
        path = request.url.path
        public = (
            not path.startswith("/api/v1")
            or path == "/api/v1/health"
            or path.startswith("/api/v1/auth/")
        )
        if not public:
            user = resolve_request_user(request)
            if user is None:
                return JSONResponse(
                    {"detail": "Authentication required"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Cookie"},
                )
            if user["must_change_password"]:
                return JSONResponse(
                    {"detail": "PASSWORD_CHANGE_REQUIRED"},
                    status_code=403,
                )
        return await call_next(request)

    app.include_router(auth_router)
    app.include_router(users_router)
    app.include_router(teams_router)
    app.include_router(approvals_router)
    app.include_router(datasets_router)
    app.include_router(rules_router)
    app.include_router(reports_router)
    app.include_router(rules_draft_router)
    app.include_router(strategies_router)

    @app.get("/api/v1/health")
    def health() -> dict[str, Any]:
        """Expose a compact readiness check."""
        return {
            "status": "ok",
            "sample_exists": context.samples.db_path.exists(),
        }

    @app.get("/api/v1/monitoring/summary")
    def monitoring_summary(
        _: dict[str, Any] = Depends(require_admin),
    ) -> dict[str, Any]:
        """Return operational counters without exposing customer-level data."""
        runs = context.store.list_runs()
        return {
            "status": "ok",
            "counts": {
                "users": len(context.identity.list_users()),
                "teams": len(context.team_store.list_all()),
                "rules": len(context.rule_store.list_all()),
                "strategies": len(context.strategy_store.list_all()),
                "datasets": len(
                    [item for item in context.dataset_store.list_all() if not item["deleted_at"]]
                ),
                "reports": len(context.report_store.list_all()),
                "runs": len(runs),
                "queued_runs": sum(item["status"] in {"QUEUED", "RUNNING"} for item in runs),
                "failed_runs": sum(item["status"] == "FAILED" for item in runs),
            },
            "storage": {
                "app_db_bytes": Path(app_db).stat().st_size if Path(app_db).exists() else 0,
                "sample_db_bytes": (
                    context.samples.db_path.stat().st_size
                    if context.samples.db_path.exists()
                    else 0
                ),
            },
        }

    @app.get("/api/v1/samples")
    def list_samples() -> dict[str, Any]:
        """List samples and headline profile."""
        if not context.samples.list_samples():
            return {"samples": []}
        return {
            "samples": [
                {
                    **item,
                    "profile": context.samples.info(),
                }
                for item in context.samples.list_samples()
            ]
        }

    @app.get("/api/v1/samples/{sample_id}/fields")
    def list_fields(sample_id: str) -> dict[str, Any]:
        """Return the field dictionary for an editor."""
        if sample_id != "risk_test_wide":
            raise HTTPException(status_code=404, detail=f"Unknown sample: {sample_id}")
        return {
            "sample_id": sample_id,
            "fields": context.samples.fields(),
            "profile": context.samples.info(),
            "quality": context.samples.quality_summary(),
        }

    @app.get("/api/v1/samples/{sample_id}/quality")
    def sample_quality(sample_id: str) -> dict[str, Any]:
        """Return sample integrity and missingness counters."""
        if sample_id != "risk_test_wide":
            raise HTTPException(status_code=404, detail=f"Unknown sample: {sample_id}")
        return context.samples.quality_summary()

    @app.get("/api/v1/policy-drafts")
    def list_drafts(
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """List editable drafts."""
        return {
            "drafts": context.store.list_drafts(
                user["id"],
                is_admin=user["role"] == "admin",
            )
        }

    @app.post("/api/v1/policy-drafts", status_code=201)
    def create_draft(
        payload: DraftCreateDTO,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Create a new mutable draft."""
        try:
            spec = _draft_spec(payload)
            return context.store.create_draft(spec, owner_user_id=user["id"]).to_dict()
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.get("/api/v1/policy-drafts/{draft_id}")
    def get_draft(
        draft_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Load a draft."""
        try:
            return _draft_for_user(context, user, draft_id).to_dict()
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.put("/api/v1/policy-drafts/{draft_id}")
    def update_draft(
        draft_id: str,
        payload: DraftUpdateDTO,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Save a draft with revision conflict protection."""
        try:
            _draft_for_user(context, user, draft_id)
            updated = context.store.update_draft(
                draft_id,
                payload.revision,
                _draft_spec(payload),
            )
            return updated.to_dict()
        except RevisionConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/api/v1/policy-drafts/{draft_id}/validate")
    def validate_draft(
        draft_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Validate structure and field references for a draft."""
        try:
            draft = _draft_for_user(context, user, draft_id)
            plan = compile_policy(draft.spec, _field_names(context))
            return {
                "valid": plan.valid,
                "issues": [issue.to_dict() for issue in plan.issues],
                "warnings": [item.to_dict() for item in plan.warnings],
                "execution_plan": plan.execution_plan(),
            }
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.post("/api/v1/policy-drafts/{draft_id}/freeze")
    def freeze_draft(
        draft_id: str,
        body: dict[str, int] | None = None,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Freeze an exact draft revision as an immutable version."""
        revision = (body or {}).get("revision")
        if revision is None:
            raise HTTPException(status_code=400, detail="revision is required")
        try:
            _draft_for_user(context, user, draft_id)
            version = context.store.freeze_version(draft_id, revision)
            context.store.set_draft_status(draft_id, "review")
            return version
        except RevisionConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.get("/api/v1/policy-drafts/{draft_id}/versions")
    def list_versions(
        draft_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """List immutable policy snapshots."""
        try:
            _draft_for_user(context, user, draft_id)
            return {"versions": context.store.list_versions(draft_id)}
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.post("/api/v1/backtests", status_code=202)
    def start_backtest(
        payload: BacktestRequestDTO,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Queue a backtest against an exact draft revision."""
        try:
            _draft_for_user(context, user, payload.draft_id)
            context.dataset_registry.reader_for_user(user, payload.sample_id)
            return context.backtests.submit(
                payload.draft_id,
                payload.revision,
                payload.sample_id,
                {
                    "split": payload.split,
                    "manual_resolution": payload.manual_resolution,
                    "min_sample": payload.min_sample,
                },
                owner_user_id=user["id"],
                triggered_by_name=user["display_name"],
            )
        except RevisionConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.get("/api/v1/backtests/{run_id}")
    def get_run(
        run_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Read run status and its completed read model."""
        try:
            return _run_for_user(context, user, run_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.get("/api/v1/backtests/{run_id}/result")
    def get_result(
        run_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Return only the completed read model."""
        try:
            run = _run_for_user(context, user, run_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        if run["status"] != "COMPLETED" or not run["result"]:
            raise HTTPException(status_code=409, detail="Run is not completed")
        return run["result"]

    @app.get("/api/v1/backtests/{run_id}/tree")
    def get_tree(
        run_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Return the result tree with node metrics."""
        result = get_result(run_id, user)
        return result["tree"]

    @app.get("/api/v1/backtests/{run_id}/metrics")
    def get_metrics(
        run_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Return the portfolio summary and chart series."""
        result = get_result(run_id, user)
        return {"summary": result["summary"], "charts": result["charts"]}

    @app.get("/api/v1/backtests")
    def list_runs(
        draft_id: str | None = None,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """List recent runs."""
        runs = context.store.list_runs(draft_id)
        if user["role"] != "admin":
            visible = []
            for run in runs:
                try:
                    _run_for_user(context, user, run["id"])
                except HTTPException:
                    continue
                visible.append(run)
            runs = visible
        return {"runs": runs}

    @app.get("/api/v1/backtests/{run_id}/report", response_class=HTMLResponse)
    def get_report(
        run_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> HTMLResponse:
        """Render a printable HTML report from the deterministic result."""
        try:
            run = _run_for_user(context, user, run_id)
            return HTMLResponse(build_report_html(run))
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/api/v1/backtests/{run_id}/approve")
    def approve_run(
        run_id: str,
        payload: ApprovalDTO,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Record an explicit review decision, separate from Agent output."""
        try:
            run = _run_for_user(context, user, run_id)
            if user["role"] != "admin" and run.get("owner_user_id") != user["id"]:
                raise HTTPException(status_code=403, detail="Only the run owner can approve it")
            if run["status"] != "COMPLETED":
                raise HTTPException(status_code=409, detail="Run is not completed")
            approval = context.store.create_approval(
                run_id,
                user["display_name"],
                payload.decision,
                payload.comment.strip(),
                reviewer_user_id=user["id"],
                strategy_version_id=run.get("strategy_version_id"),
            )
            draft = context.store.get_draft(run["draft_id"])
            if payload.decision == "approved" and draft.revision == run["revision"]:
                context.store.set_draft_status(run["draft_id"], "approved")
            return approval
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.get("/api/v1/backtests/{run_id}/approvals")
    def list_approvals(
        run_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Return approval history for a run."""
        try:
            _run_for_user(context, user, run_id)
            return {"approvals": context.store.list_approvals(run_id)}
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.post("/api/v1/agent/sessions", status_code=201)
    def create_session(
        payload: SessionCreateDTO,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Create a conversation tied to a draft."""
        try:
            if payload.draft_id:
                _draft_for_user(context, user, payload.draft_id)
            session = context.agent.create_session(
                payload.draft_id,
                owner_user_id=user["id"],
                dataset_id=payload.dataset_id,
            )
            return {**session, "messages": []}
        except (KeyError, IndexError) as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.get("/api/v1/agent/sessions/{session_id}")
    def get_session(
        session_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Load a session and its message history."""
        try:
            session = _session_for_user(context, user, session_id)
            return {
                **session,
                "messages": context.store.list_messages(session_id),
            }
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @app.post("/api/v1/agent/sessions/{session_id}/messages")
    def send_message(
        session_id: str,
        payload: MessageDTO,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Send a natural-language policy instruction."""
        try:
            _session_for_user(context, user, session_id)
            return context.agent.handle_message(
                session_id,
                payload.content,
                actor=user,
            )
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except (ValueError, RevisionConflict) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/api/v1/agent/proposals/{proposal_id}/apply")
    def apply_proposal(
        proposal_id: str,
        payload: ProposalApplyDTO,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Apply a proposal only after an explicit user action."""
        try:
            proposal = context.store.get_proposal(proposal_id)
            _session_for_user(context, user, proposal.session_id)
            result = context.agent.apply_proposal(
                proposal_id,
                run_after=payload.run_after,
                actor=user,
            )
            return {
                "proposal": result["proposal"],
                "draft": result["draft"].to_dict(),
                "run": result.get("run"),
            }
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except (ValueError, RevisionConflict) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/api/v1/agent/proposals/{proposal_id}/impact")
    def proposal_impact(
        proposal_id: str,
        user: dict[str, Any] = Depends(require_ready_user),
    ) -> dict[str, Any]:
        """Preview a proposal's summary impact without applying it."""
        try:
            proposal = context.store.get_proposal(proposal_id)
            _session_for_user(context, user, proposal.session_id)
            return context.agent.estimate_proposal(proposal_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except (ValueError, RevisionConflict) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.get("/")
    def index() -> FileResponse:
        """Serve the local workbench shell."""
        index_file = WEB_DIST / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Web client is not installed")
        return FileResponse(index_file)

    if (WEB_DIST / "assets").exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")
    return app


app = create_app()
