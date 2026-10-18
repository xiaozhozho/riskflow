"""Optional OpenAI-compatible planner for natural-language policy proposals.

The planner only receives field metadata and policy structure, never raw
customer rows. Its output is still a proposal validated by the deterministic
policy compiler before it can be applied.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Protocol

import httpx


@dataclass(frozen=True)
class PlannerResult:
    """Structured proposal returned by a language-model planner."""

    operations: list[dict[str, Any]]
    reply: str = "已生成策略变更提案，请确认后应用。"


class Planner(Protocol):
    """Port for an optional language-model intent planner."""

    def propose(
        self,
        message: str,
        draft: dict[str, Any],
        fields: list[dict[str, Any]],
    ) -> PlannerResult | None:
        """Return a policy proposal or None when unavailable."""


class OpenAICompatiblePlanner:
    """Small HTTP adapter for an internal OpenAI-compatible model gateway."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> OpenAICompatiblePlanner | None:
        """Create the planner only when explicit gateway settings exist."""
        base_url = os.getenv("RISKFLOW_LLM_BASE_URL", "").strip()
        api_key = os.getenv("RISKFLOW_LLM_API_KEY", "").strip()
        model = os.getenv("RISKFLOW_LLM_MODEL", "").strip()
        if not base_url or not api_key or not model:
            return None
        return cls(base_url, api_key, model)

    def propose(
        self,
        message: str,
        draft: dict[str, Any],
        fields: list[dict[str, Any]],
    ) -> PlannerResult | None:
        """Ask the model for an operations array constrained to policy edits."""
        field_context = [
            {
                "name": item["name"],
                "dtype": item["dtype"],
                "description": item["description"],
            }
            for item in fields
            if item.get("is_risk_feature")
        ]
        system = (
            "你是银行信贷策略编辑助手。只输出 JSON，不输出 Markdown。"
            '输出格式为 {"operations": [...], "reply": "..."}。'
            "operations 只允许 add_node、update_node、move_node、delete_node、reorder_nodes。"
            'add_node 必须是 {"op":"add_node","node":{...}}，node 必须包含 '
            "id（临时字符串）、parent_id、order、node_type、tag、condition、reason_code。"
            "node_type 只能是 accept、block、manual、branch；accept/manual 不得有子节点。"
            "condition 只允许 all/any/not 或 {field,operator,value}，operator 只能是 "
            "eq,ne,lt,le,gt,ge,in,not_in,between,is_null,not_null,contains。"
            "不得修改已审批版本，不得生成 SQL、Python 或 JavaScript。"
            "如果需求不明确，operations 返回空列表并在 reply 中提出澄清问题。"
        )
        user = json.dumps(
            {
                "message": message,
                "draft": draft,
                "fields": field_context,
            },
            ensure_ascii=False,
        )
        response = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.strip("`").removeprefix("json").strip()
        parsed = json.loads(content)
        operations = parsed.get("operations", [])
        if not isinstance(operations, list) or len(operations) > 10:
            return None
        return PlannerResult(
            operations=operations,
            reply=str(parsed.get("reply") or "已生成策略变更提案，请确认后应用。"),
        )
