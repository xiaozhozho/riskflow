"""Agent orchestration over deterministic policy and backtest services."""

from __future__ import annotations

from typing import Any

from riskflow.agent.llm import Planner
from riskflow.agent.parser import (
    parse_add_rule,
    parse_delete,
    parse_move,
    parse_split,
    parse_update_rule,
)
from riskflow.application.backtest_service import BacktestService
from riskflow.application.dataset_registry import DatasetRegistry
from riskflow.application.sample_service import SampleService
from riskflow.application.store import AppStore, RevisionConflict
from riskflow.domain.backtest import BacktestConfig
from riskflow.domain.policy import PolicySpec, normalize_node_type, suggest_node_order
from riskflow.engine.compiler import compile_policy
from riskflow.engine.executor import evaluate_policy


class AgentService:
    """A conservative, auditable policy agent.

    The current adapter is rule-based and fully local. The same tool contracts
    can be backed by an internal LLM gateway; mutation still goes through a
    PolicyProposal and explicit apply endpoint.
    """

    def __init__(
        self,
        store: AppStore,
        samples: SampleService,
        backtests: BacktestService,
        planner: Planner | None = None,
        datasets: DatasetRegistry | None = None,
    ) -> None:
        self.store = store
        self.samples = samples
        self.backtests = backtests
        self.planner = planner
        self.datasets = datasets

    def create_session(
        self,
        draft_id: str | None = None,
        *,
        owner_user_id: str | None = None,
        dataset_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a session bound to the default or selected draft."""
        if draft_id is None:
            drafts = self.store.list_drafts(owner_user_id)
            if not drafts:
                raise KeyError("No policy draft is available")
            draft_id = drafts[0]["id"]
        return self.store.create_session(
            draft_id,
            owner_user_id=owner_user_id,
            dataset_id=dataset_id,
        )

    def handle_message(
        self,
        session_id: str,
        content: str,
        actor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Process one user message and return a machine-readable response."""
        content = content.strip()
        if not content:
            raise ValueError("message must not be empty")
        session = self.store.get_session(session_id)
        draft = self.store.get_draft(session["draft_id"])
        dataset_id = session.get("dataset_id") or "risk_test_wide"
        reader = self._reader(dataset_id)
        dataset_fields = self._fields(reader)
        self.store.append_message(session_id, "user", content)
        pending = self.store.pending_proposal(session_id)

        if any(word in content for word in ("确认", "应用")) and pending:
            result = self.apply_proposal(
                pending.id,
                run_after="回测" in content or "运行" in content,
                actor=actor,
            )
            response = {
                "reply": "已应用策略变更。"
                + (
                    f" 回测任务已创建：{result['run']['id']}"
                    if result.get("run")
                    else " 你可以继续要求我运行回测。"
                ),
                "proposal": result["proposal"],
                "draft": result["draft"].to_dict(),
                "run": result.get("run"),
            }
            self.store.append_message(session_id, "assistant", response["reply"], response)
            return response

        if "报告" in content:
            last_run_id = session.get("last_run_id")
            if last_run_id:
                response = {
                    "reply": "报告已可从回测结果页打开。",
                    "run_id": last_run_id,
                    "report_url": f"/api/v1/backtests/{last_run_id}/report",
                }
                self.store.append_message(session_id, "assistant", response["reply"], response)
                return response
            response = {
                "reply": "当前会话还没有回测运行，请先让我运行一次回测。",
            }
            self.store.append_message(session_id, "assistant", response["reply"], response)
            return response

        if any(word in content for word in ("回测", "运行", "试算")):
            if pending:
                response = {
                    "reply": "当前有未确认的策略提案，请先说“确认并回测”，或先拒绝该提案。",
                    "proposal": pending.to_dict(),
                    "requires_confirmation": True,
                }
                self.store.append_message(session_id, "assistant", response["reply"], response)
                return response
            run = self.backtests.submit(
                draft.id,
                draft.revision,
                dataset_id,
                {"split": parse_split(content), "manual_resolution": "separate"},
                owner_user_id=actor["id"] if actor else session.get("owner_user_id"),
                triggered_by_name=actor["display_name"] if actor else None,
            )
            self.store.update_session_run(session_id, run["id"])
            response = {
                "reply": f"已提交回测任务 {run['id']}，完成后可查看结果和报告。",
                "run": run,
            }
            self.store.append_message(session_id, "assistant", response["reply"], response)
            return response

        if any(word in content for word in ("新增", "添加", "插入", "规则")):
            fields = {item["name"]: item["dtype"] for item in dataset_fields}
            operation = parse_add_rule(
                content, fields, [node.to_dict() for node in draft.spec.nodes]
            )
            if operation is None:
                planner_result = self._planner_proposal(
                    content,
                    draft,
                    dataset_fields,
                )
                if planner_result is not None:
                    proposal = self.store.create_proposal(
                        session_id=session_id,
                        draft_id=draft.id,
                        base_revision=draft.revision,
                        operations=planner_result.operations,
                        message=planner_result.reply,
                    )
                    response = {
                        "reply": planner_result.reply,
                        "proposal": proposal.to_dict(),
                        "requires_confirmation": True,
                    }
                    self.store.append_message(session_id, "assistant", response["reply"], response)
                    return response
                response = {
                    "reply": (
                        "我还不能确定要新增的规则条件。请明确字段、比较符和数值，"
                        "例如“新增规则：人行征信评分低于 420 且近 3 个月查询次数大于 3，拒绝”。"
                    ),
                    "needs_clarification": True,
                }
                self.store.append_message(session_id, "assistant", response["reply"], response)
                return response
            proposal = self.store.create_proposal(
                session_id=session_id,
                draft_id=draft.id,
                base_revision=draft.revision,
                operations=[operation],
                message=f"新增规则：{operation['node']['tag']}",
            )
            response = {
                "reply": (
                    f"我生成了规则提案：{operation['node']['tag']}。"
                    "请检查 Diff 后确认；确认后才会修改草稿。"
                ),
                "proposal": proposal.to_dict(),
                "requires_confirmation": True,
            }
            self.store.append_message(session_id, "assistant", response["reply"], response)
            return response

        move = parse_move(content)
        if move:
            proposal = self.store.create_proposal(
                session_id=session_id,
                draft_id=draft.id,
                base_revision=draft.revision,
                operations=[move],
                message="调整规则树父节点",
            )
            response = {
                "reply": "我生成了树结构调整提案，请确认后应用。",
                "proposal": proposal.to_dict(),
                "requires_confirmation": True,
            }
            self.store.append_message(session_id, "assistant", response["reply"], response)
            return response

        fields = {item["name"]: item["dtype"] for item in dataset_fields}
        update = parse_update_rule(
            content,
            fields,
            [node.to_dict() for node in draft.spec.nodes],
        )
        if update:
            proposal = self.store.create_proposal(
                session_id=session_id,
                draft_id=draft.id,
                base_revision=draft.revision,
                operations=[update],
                message="修改现有规则",
            )
            response = {
                "reply": "我生成了规则修改提案，请确认后应用。",
                "proposal": proposal.to_dict(),
                "requires_confirmation": True,
            }
            self.store.append_message(session_id, "assistant", response["reply"], response)
            return response

        delete = parse_delete(content)
        if delete:
            proposal = self.store.create_proposal(
                session_id=session_id,
                draft_id=draft.id,
                base_revision=draft.revision,
                operations=[delete],
                message="删除规则节点",
            )
            response = {
                "reply": "我生成了删除提案，请确认后应用。",
                "proposal": proposal.to_dict(),
                "requires_confirmation": True,
            }
            self.store.append_message(session_id, "assistant", response["reply"], response)
            return response

        response = {
            "reply": (
                f"当前策略「{draft.name}」版本 {draft.version}，"
                f"草稿 revision {draft.revision}，共 {len(draft.spec.nodes)} 条规则。"
                "你可以让我新增、移动或删除规则，或者要求按 OOT 样本运行回测。"
            ),
            "draft": draft.to_dict(),
        }
        self.store.append_message(session_id, "assistant", response["reply"], response)
        return response

    def _planner_proposal(
        self,
        content: str,
        draft: Any,
        fields: list[dict[str, Any]],
    ):
        """Use the optional language-model planner as a guarded fallback."""
        if self.planner is None:
            return None
        try:
            return self.planner.propose(
                content,
                draft.to_dict(),
                fields,
            )
        except Exception:
            return None

    def apply_proposal(
        self,
        proposal_id: str,
        run_after: bool = False,
        actor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Apply a pending proposal to its draft after validation."""
        proposal = self.store.get_proposal(proposal_id)
        if proposal.status != "pending":
            raise ValueError(f"Proposal {proposal_id} is already {proposal.status}.")
        draft = self.store.get_draft(proposal.draft_id)
        session = self.store.get_session(proposal.session_id)
        dataset_id = session.get("dataset_id") or "risk_test_wide"
        reader = self._reader(dataset_id)
        if draft.revision != proposal.base_revision:
            raise RevisionConflict(
                f"Proposal is stale: base revision {proposal.base_revision}, "
                f"draft revision {draft.revision}."
            )
        spec = self._apply_operations(draft.spec, proposal.operations)
        field_names = [field["name"] for field in self._fields(reader)]
        issues = compile_policy(spec, field_names).issues
        errors = [issue.message for issue in issues if issue.severity == "error"]
        if errors:
            raise ValueError("; ".join(errors))
        updated = self.store.update_draft(draft.id, draft.revision, spec)
        self.store.mark_proposal(proposal.id, "applied", updated.revision)
        run = None
        if run_after:
            run = self.backtests.submit(
                updated.id,
                updated.revision,
                dataset_id,
                {"split": "all", "manual_resolution": "separate"},
                owner_user_id=actor["id"] if actor else None,
                triggered_by_name=actor["display_name"] if actor else None,
            )
            self.store.update_session_run(proposal.session_id, run["id"])
        return {
            "proposal": {
                **proposal.to_dict(),
                "status": "applied",
                "applied_revision": updated.revision,
            },
            "draft": updated,
            "run": run,
        }

    def estimate_proposal(self, proposal_id: str) -> dict[str, Any]:
        """Evaluate a pending proposal in memory without mutating its draft."""
        proposal = self.store.get_proposal(proposal_id)
        if proposal.status != "pending":
            raise ValueError(f"Proposal {proposal_id} is already {proposal.status}.")
        draft = self.store.get_draft(proposal.draft_id)
        if draft.revision != proposal.base_revision:
            raise RevisionConflict(
                f"Proposal is stale: base revision {proposal.base_revision}, "
                f"draft revision {draft.revision}."
            )
        session = self.store.get_session(proposal.session_id)
        dataset_id = session.get("dataset_id") or "risk_test_wide"
        reader = self._reader(dataset_id)
        frame = reader.load_frame()
        candidate_spec = self._apply_operations(draft.spec, proposal.operations)
        columns = set(frame.columns)
        config = BacktestConfig(split="all", manual_resolution="separate")
        base = evaluate_policy(draft.spec, frame, config, columns=columns)
        candidate = evaluate_policy(candidate_spec, frame, config, columns=columns)
        metrics = ("approval_rate", "bad_capture", "remaining_bad_rate", "risk_reduction")
        return {
            "proposal_id": proposal_id,
            "draft_id": draft.id,
            "revision": draft.revision,
            "dataset_id": dataset_id,
            "base_summary": base.summary,
            "candidate_summary": candidate.summary,
            "delta": {
                metric: candidate.summary[metric] - base.summary[metric] for metric in metrics
            },
        }

    def _reader(self, dataset_id: str) -> Any:
        if self.datasets is not None:
            return self.datasets.reader_for_execution(dataset_id)
        return self.samples

    def _fields(self, reader: Any) -> list[dict[str, Any]]:
        fields = reader.fields
        return list(fields() if callable(fields) else fields)

    def _apply_operations(self, spec: PolicySpec, operations: list[dict[str, Any]]) -> PolicySpec:
        """Apply a small, explicit policy-patch language."""
        nodes = [node.to_dict() for node in spec.nodes]
        for operation in operations:
            op = operation.get("op")
            if op == "add_node":
                node = operation["node"]
                if any(item["id"] == node["id"] for item in nodes):
                    raise ValueError(f"Node ID already exists: {node['id']}")
                current = PolicySpec.from_dict({**spec.to_dict(), "nodes": nodes})
                node_type = normalize_node_type(
                    node.get("node_type"),
                    node.get("action"),
                )
                node["order"] = suggest_node_order(
                    current.nodes,
                    node.get("parent_id"),
                    node_type,
                    int(node.get("order", 0)),
                )
                nodes.append(node)
            elif op == "update_node":
                node_id = operation["node_id"]
                index = next((i for i, item in enumerate(nodes) if item["id"] == node_id), None)
                if index is None:
                    raise ValueError(f"Unknown node: {node_id}")
                merged = {**nodes[index], **operation.get("node", {})}
                nodes[index] = merged
            elif op == "move_node":
                node_id = operation["node_id"]
                parent_id = operation.get("parent_id")
                node = next((item for item in nodes if item["id"] == node_id), None)
                if node is None:
                    raise ValueError(f"Unknown node: {node_id}")
                if parent_id == node_id:
                    raise ValueError("A node cannot be its own parent.")
                node["parent_id"] = parent_id
                if "order" in operation:
                    node["order"] = int(operation["order"])
            elif op == "delete_node":
                node_id = operation["node_id"]
                node = next((item for item in nodes if item["id"] == node_id), None)
                if node is None:
                    raise ValueError(f"Unknown node: {node_id}")
                parent_id = node.get("parent_id")
                nodes = [item for item in nodes if item["id"] != node_id]
                for child in nodes:
                    if child.get("parent_id") == node_id:
                        child["parent_id"] = parent_id
            elif op == "reorder_nodes":
                order = 10
                ids = operation.get("node_ids", [])
                for node_id in ids:
                    node = next((item for item in nodes if item["id"] == node_id), None)
                    if node is not None:
                        node["order"] = order
                        order += 10
            else:
                raise ValueError(f"Unsupported policy operation: {op}")
        return PolicySpec.from_dict({**spec.to_dict(), "nodes": nodes})
