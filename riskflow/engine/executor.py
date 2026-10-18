"""Execute a compiled policy against an application sample."""

from __future__ import annotations

from collections import Counter
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from riskflow.core.metrics import wilson_interval
from riskflow.domain.backtest import BacktestConfig, BacktestResult
from riskflow.domain.policy import PolicyAction, PolicyNodeType, PolicySpec, RuleNode
from riskflow.engine.compiler import CompiledPlan, compile_policy


def _interval(numerator: int, denominator: int) -> dict[str, float]:
    """Return a Wilson interval in the JSON shape consumed by the UI."""
    low, high = wilson_interval(numerator, denominator)
    return {"low": low, "high": high}


def _condition_mask(df: pd.DataFrame, condition: dict[str, Any], expr: str | None) -> np.ndarray:
    """Evaluate one structured condition or a sandboxed legacy expression."""
    if expr:
        from riskflow.core.schema import validate_expr

        safe_expr = validate_expr(expr)
        work = df.reset_index(drop=True).copy()
        work["_row_id"] = np.arange(len(work))
        con = duckdb.connect(config={"enable_external_access": "false"})
        try:
            con.register("scope", work)
            found = con.sql(f"select _row_id from scope where ({safe_expr})").fetchall()
            mask = np.zeros(len(df), dtype=bool)
            if found:
                mask[np.asarray([row[0] for row in found], dtype=int)] = True
            return mask
        finally:
            con.close()
    return _structured_mask(df, condition)


def _structured_mask(df: pd.DataFrame, condition: dict[str, Any]) -> np.ndarray:
    """Evaluate an all/any/not condition tree on a frame."""
    if not isinstance(condition, dict) or not condition:
        return np.ones(len(df), dtype=bool)
    if "all" in condition:
        mask = np.ones(len(df), dtype=bool)
        for child in condition["all"]:
            mask &= _structured_mask(df, child)
        return mask
    if "any" in condition:
        mask = np.zeros(len(df), dtype=bool)
        for child in condition["any"]:
            mask |= _structured_mask(df, child)
        return mask
    if "not" in condition:
        return ~_structured_mask(df, condition["not"])

    field = condition.get("field")
    operator = condition.get("operator")
    value = condition.get("value")
    series = df[field]
    if operator == "is_null":
        return series.isna().to_numpy()
    if operator == "not_null":
        return series.notna().to_numpy()
    if operator == "contains":
        return series.astype(str).str.contains(str(value), case=False, na=False).to_numpy()
    if operator == "in":
        return series.isin(list(value)).to_numpy()
    if operator == "not_in":
        return (~series.isin(list(value))).to_numpy()
    if operator == "between":
        return (series >= value[0]) & (series <= value[1])
    if operator == "eq":
        return (series == value).to_numpy()
    if operator == "ne":
        return (series != value).to_numpy()
    if operator == "lt":
        return (series < value).to_numpy()
    if operator == "le":
        return (series <= value).to_numpy()
    if operator == "gt":
        return (series > value).to_numpy()
    if operator == "ge":
        return (series >= value).to_numpy()
    raise ValueError(f"Unsupported operator: {operator!r}")


def _node_metric(
    node: RuleNode,
    scope_total: int,
    matched: np.ndarray,
    target: np.ndarray,
    root_bad: int,
    root_total: int,
    min_sample: int,
) -> dict[str, Any]:
    """Build one node metric record from matched row positions."""
    matched_count = int(matched.sum())
    matched_bad = int(target[matched].sum()) if matched_count else 0
    risk = matched_bad / matched_count if matched_count else 0.0
    benchmark = root_bad / root_total if root_total else 0.0
    return {
        "node_id": node.id,
        "tag": node.tag,
        "node_type": node.node_type.value,
        "order": node.order,
        "parent_id": node.parent_id,
        "reason_code": node.reason_code,
        "scope_total": scope_total,
        "matched_total": matched_count,
        "remaining_total": max(0, scope_total - matched_count),
        "matched_rate": matched_count / root_total if root_total else 0.0,
        "bad": matched_bad,
        "risk": risk,
        "lift": risk / benchmark if benchmark else 0.0,
        "bad_capture": matched_bad / root_bad if root_bad else 0.0,
        "reliable": matched_count >= min_sample,
        "sample_sufficient": matched_count >= min_sample,
        "confidence_intervals": {
            "risk": _interval(matched_bad, matched_count),
            "bad_capture": _interval(matched_bad, root_bad),
        },
    }


def _summary(
    actions: np.ndarray,
    target: np.ndarray,
    manual_resolution: str,
) -> dict[str, Any]:
    """Compute count-based portfolio metrics."""
    total = int(len(target))
    bad = int(target.sum())
    good = total - bad
    block = int((actions == PolicyAction.BLOCK.value).sum())
    manual = int((actions == PolicyAction.MANUAL.value).sum())
    accepted = int(
        np.isin(
            actions,
            [PolicyAction.ACCEPT.value, "root"],
        ).sum()
    )
    if manual_resolution == "approve":
        accepted += manual
    elif manual_resolution == "reject":
        block += manual
    remaining = np.isin(
        actions,
        [PolicyAction.ACCEPT.value, "root"],
    )
    if manual_resolution == "approve":
        remaining = remaining | (actions == PolicyAction.MANUAL.value)
    remaining_total = int(remaining.sum())
    remaining_bad = int(target[remaining].sum())
    remaining_risk = remaining_bad / remaining_total if remaining_total else 0.0
    benchmark = bad / total if total else 0.0
    captured_bad = bad - remaining_bad
    block_rate = block / total if total else 0.0
    return {
        "total": total,
        "bad": bad,
        "good": good,
        "bad_rate": benchmark,
        "approval_rate": accepted / total if total else 0.0,
        "reject_rate": block_rate,
        "manual_rate": manual / total if total else 0.0,
        "block_rate": block_rate,
        "bad_capture": (bad - remaining_bad) / bad if bad else 0.0,
        "remaining_total": remaining_total,
        "remaining_bad": remaining_bad,
        "remaining_bad_rate": remaining_risk,
        "risk_reduction": (benchmark - remaining_risk) / benchmark if benchmark else 0.0,
        "confidence_intervals": {
            "bad_rate": _interval(bad, total),
            "approval_rate": _interval(accepted, total),
            "reject_rate": _interval(block, total),
            "manual_rate": _interval(manual, total),
            "bad_capture": _interval(captured_bad, bad),
            "remaining_bad_rate": _interval(remaining_bad, remaining_total),
        },
        "evidence": {
            "confidence_level": 0.95,
            "method": "wilson",
        },
    }


def _tree(
    plan: CompiledPlan,
    metrics: dict[str, dict[str, Any]],
    parent_id: str | None = None,
) -> dict[str, Any]:
    """Build a UI tree from compiled parent/child relationships."""
    children = []
    for node in plan.children.get(parent_id, []):
        children.append(
            {
                **metrics.get(node.id, {"node_id": node.id, "tag": node.tag}),
                "children": _tree(plan, metrics, node.id)["children"],
            }
        )
    if parent_id is not None:
        node = plan.policy.node_map[parent_id]
        return {
            "node_id": node.id,
            "tag": node.tag,
            "node_type": node.node_type.value,
            "next_id": node.next_id,
            "children": children,
        }
    return {
        "node_id": "root",
        "tag": "Root",
        "node_type": "accept",
        "children": children,
    }


def evaluate_policy_with_decisions(
    policy: PolicySpec | dict[str, Any],
    sample: pd.DataFrame,
    config: BacktestConfig | None = None,
    columns: set[str] | None = None,
) -> tuple[BacktestResult, pd.DataFrame]:
    """Execute a policy and return the read model plus row-level decisions."""
    config = config or BacktestConfig()
    spec = policy if isinstance(policy, PolicySpec) else PolicySpec.from_dict(policy)
    plan = compile_policy(spec, columns or set(sample.columns))
    if not plan.valid:
        raise ValueError("; ".join(issue.message for issue in plan.issues))
    if config.target not in sample.columns:
        raise ValueError(f"target column {config.target!r} not in sample")
    if config.key not in sample.columns:
        raise ValueError(f"key column {config.key!r} not in sample")
    frame = sample
    if config.split != "all":
        if "sample_split" not in frame.columns:
            raise ValueError("sample_split column is required for split filtering")
        frame = frame[frame["sample_split"] == config.split].copy()
    frame = frame.reset_index(drop=True)
    if frame.empty:
        raise ValueError(f"sample split {config.split!r} is empty")
    raw_target = pd.to_numeric(frame[config.target], errors="coerce")
    valid_target = raw_target.isin([0, 1])
    unknown = int((~valid_target).sum())
    if not valid_target.any():
        raise ValueError("No matured binary target rows are available for this split")
    frame = frame.loc[valid_target].reset_index(drop=True)
    target = raw_target.loc[valid_target].astype(int).to_numpy()
    actions = np.full(len(frame), "root", dtype=object)
    rule_ids = np.full(len(frame), "root", dtype=object)
    reason_codes = np.full(len(frame), "DEFAULT_ACCEPT", dtype=object)
    metrics: dict[str, dict[str, Any]] = {}
    root_bad = int(target.sum())
    root_total = len(target)

    def process(parent_id: str | None, scope: np.ndarray) -> np.ndarray:
        current = scope.copy()
        for node in plan.children.get(parent_id, []):
            if len(current) == 0:
                matched = np.zeros(len(frame), dtype=bool)
            else:
                work = frame.iloc[current]
                local = _condition_mask(work, node.condition, node.expr)
                matched = np.zeros(len(frame), dtype=bool)
                matched[current[local]] = True
            metrics[node.id] = _node_metric(
                node,
                scope_total=len(current),
                matched=matched,
                target=target,
                root_bad=root_bad,
                root_total=root_total,
                min_sample=config.min_sample,
            )
            local_matched = np.zeros(len(current), dtype=bool)
            if len(current):
                # Recompute the local mask for removal without relying on row order.
                work = frame.iloc[current]
                local_matched = _condition_mask(work, node.condition, node.expr)
            if node.node_type == PolicyNodeType.BRANCH:
                branch_scope = current[local_matched]
                rule_ids[branch_scope] = node.id
                reason_codes[branch_scope] = node.reason_code or "BRANCH_ROUTE"
                process(node.id, branch_scope)
                current = current[~local_matched]
            elif node.node_type == PolicyNodeType.BLOCK:
                actions[matched] = node.node_type.value
                rule_ids[matched] = node.id
                reason_codes[matched] = node.reason_code or node.node_type.value.upper()
                current = process(node.id, current[~local_matched])
            elif node.node_type in (PolicyNodeType.ACCEPT, PolicyNodeType.MANUAL):
                actions[matched] = node.node_type.value
                rule_ids[matched] = node.id
                reason_codes[matched] = node.reason_code or node.node_type.value.upper()
                current = current[~local_matched]
        return current

    process(None, np.arange(len(frame), dtype=int))
    summary = _summary(actions, target, config.manual_resolution)
    summary["unknown"] = unknown
    summary["raw_total"] = int(len(frame) + unknown)
    tree = _tree(plan, metrics)
    decision_counter = Counter(actions.tolist())
    decision_counts = {str(key): int(value) for key, value in decision_counter.items()}
    chart_nodes = [
        row for row in metrics.values() if row["node_type"] == PolicyNodeType.BLOCK.value
    ]
    chart_nodes.sort(key=lambda row: (row["order"], row["node_id"]))
    cumulative_bad = 0
    cumulative_total = 0
    cumulative = []
    for row in chart_nodes:
        cumulative_bad += row["bad"]
        cumulative_total += row["matched_total"]
        cumulative.append(
            {
                "node_id": row["node_id"],
                "tag": row["tag"],
                "cum_bad": cumulative_bad,
                "cum_total": cumulative_total,
                "cum_bad_capture": cumulative_bad / root_bad if root_bad else 0.0,
            }
        )
    monthly = []
    if "vintage_month" in frame.columns:
        grouped = frame.assign(
            _accepted=np.isin(
                actions,
                [PolicyAction.ACCEPT.value, "root"],
            ),
            _bad=target,
        ).groupby("vintage_month", observed=True)
        for month, group in grouped:
            monthly.append(
                {
                    "month": str(month),
                    "total": int(len(group)),
                    "approval_rate": float(group["_accepted"].mean()),
                    "bad_rate": float(group["_bad"].mean()),
                }
            )
    charts = {
        "decisions": [
            {
                "action": action,
                "count": count,
                "rate": count / root_total if root_total else 0.0,
            }
            for action, count in sorted(decision_counts.items())
        ],
        "nodes": chart_nodes,
        "cumulative": cumulative,
        "monthly": monthly,
    }
    sample_info = {
        "sample_id": (
            str(frame.get("sample_id", "risk_test_wide").iloc[0])
            if "sample_id" in frame.columns
            else "risk_test_wide"
        ),
        "split": config.split,
        "rows": root_total,
        "unknown": unknown,
        "bad": root_bad,
        "bad_rate": root_bad / root_total if root_total else 0.0,
        "start_date": str(frame["application_date"].min()) if "application_date" in frame else "",
        "end_date": str(frame["application_date"].max()) if "application_date" in frame else "",
    }
    result = BacktestResult(
        summary=summary,
        node_metrics=[metrics[node.id] for node in plan.ordered if node.id in metrics],
        tree=tree,
        charts=charts,
        config=config.to_dict(),
        sample=sample_info,
        decision_counts=decision_counts,
    )
    decision_frame = frame.assign(
        _decision=actions,
        _rule_id=rule_ids,
        _reason_code=reason_codes,
        _target=target,
    )
    return result, decision_frame


def evaluate_policy(
    policy: PolicySpec | dict[str, Any],
    sample: pd.DataFrame,
    config: BacktestConfig | None = None,
    columns: set[str] | None = None,
) -> BacktestResult:
    """Execute a policy and return its stable read model."""
    result, _ = evaluate_policy_with_decisions(policy, sample, config, columns)
    return result
