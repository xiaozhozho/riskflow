"""Deterministic HTML report generation from a completed backtest run."""

from __future__ import annotations

import html
import json
from typing import Any


def _fmt_rate(value: Any) -> str:
    """Format a ratio as a percentage."""
    try:
        return f"{float(value):.2%}"
    except (TypeError, ValueError):
        return "-"


def _fmt_num(value: Any, digits: int = 2) -> str:
    """Format a numeric value with a fixed precision."""
    try:
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return "-"


def _fmt_interval(summary: dict[str, Any], metric: str) -> str:
    """Format one confidence interval for the printable report."""
    interval = (summary.get("confidence_intervals") or {}).get(metric) or {}
    low = interval.get("low")
    high = interval.get("high")
    if low is None or high is None:
        return "95% CI -"
    return f"95% CI {float(low):.1%}–{float(high):.1%}"


def _safe(value: Any) -> str:
    """Escape values embedded into HTML."""
    return html.escape(str(value if value is not None else ""), quote=True)


def build_report_html(run: dict[str, Any]) -> str:
    """Build a self-contained, printable policy backtest report."""
    if run.get("status") != "COMPLETED" or not run.get("result"):
        raise ValueError("Only completed runs can be rendered as a report.")
    result = run["result"]
    summary = result.get("summary", {})
    sample = result.get("sample", {})
    manifest = result.get("manifest", {})
    policy = result.get("policy", {})
    nodes = result.get("node_metrics", [])
    config = run.get("config", {})
    decisions = result.get("charts", {}).get("decisions", [])
    max_count = max((int(item.get("count", 0)) for item in decisions), default=1)
    decision_rows = "".join(f"""
        <tr>
          <td>{_safe(item.get("action"))}</td>
          <td>{int(item.get("count", 0)):,}</td>
          <td>{_fmt_rate(item.get("rate"))}</td>
          <td><div class="bar"><span style="width:{(int(item.get('count', 0)) / max_count) * 100:.1f}%"></span></div></td>
        </tr>
        """ for item in decisions)
    node_rows = "".join(f"""
        <tr>
          <td>{_safe(item.get("order"))}</td>
          <td>{_safe(item.get("node_id"))}</td>
          <td>{_safe(item.get("tag"))}</td>
          <td>{_safe(item.get("node_type"))}</td>
          <td>{_safe(item.get("matched_total"))}</td>
          <td>{_fmt_rate(item.get("risk"))}</td>
          <td>{_fmt_num(item.get("lift"))}</td>
          <td>{_fmt_rate(item.get("bad_capture"))}</td>
        </tr>
        """ for item in nodes)
    policy_nodes = "".join(f"""
        <tr>
          <td>{_safe(node.get("order"))}</td>
          <td>{_safe(node.get("tag"))}</td>
          <td>{_safe(node.get("node_type"))}</td>
          <td><code>{_safe(json.dumps(node.get("condition"), ensure_ascii=False))}</code></td>
          <td>{_safe(node.get("reason_code"))}</td>
        </tr>
        """ for node in policy.get("nodes", []))
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>RiskFlow 回测报告 - {_safe(policy.get("name"))}</title>
  <style>
    :root {{ color-scheme: light; }}
    body {{ margin: 0; background: #f4f7fb; color: #1c2738; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", sans-serif; }}
    .page {{ max-width: 1100px; margin: 32px auto; padding: 0 24px 48px; }}
    .hero {{ background: linear-gradient(120deg, #123c69, #1f6f8b); color: white; padding: 28px 32px; border-radius: 18px; }}
    .hero h1 {{ margin: 0 0 8px; font-size: 28px; }}
    .hero p {{ margin: 4px 0; opacity: .9; }}
    .grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin: 20px 0; }}
    .card {{ background: white; border-radius: 14px; padding: 18px; box-shadow: 0 6px 22px rgba(17, 41, 73, .07); }}
    .card .label {{ color: #607089; font-size: 13px; }}
    .card .value {{ font-size: 25px; font-weight: 700; margin-top: 8px; }}
    .card .ci {{ color: #607089; font-size: 11px; margin-top: 6px; }}
    h2 {{ margin-top: 30px; font-size: 20px; }}
    table {{ width: 100%; border-collapse: collapse; background: white; border-radius: 12px; overflow: hidden; box-shadow: 0 6px 22px rgba(17, 41, 73, .05); }}
    th, td {{ padding: 11px 13px; border-bottom: 1px solid #e8eef6; text-align: left; font-size: 13px; }}
    th {{ background: #eaf1f8; color: #33445c; }}
    code {{ font-size: 12px; white-space: pre-wrap; word-break: break-word; }}
    .bar {{ height: 10px; width: 160px; background: #e7eef6; border-radius: 99px; overflow: hidden; }}
    .bar span {{ display: block; height: 100%; background: #1f6f8b; border-radius: 99px; }}
    .note {{ color: #607089; line-height: 1.7; font-size: 13px; }}
    .pill {{ display: inline-block; background: #eaf1f8; padding: 4px 9px; border-radius: 99px; margin-right: 6px; }}
    @media (max-width: 780px) {{ .grid {{ grid-template-columns: repeat(2, 1fr); }} }}
    @media print {{ body {{ background: white; }} .page {{ margin: 0; }} .card, table {{ box-shadow: none; }} }}
  </style>
</head>
<body>
<main class="page">
  <section class="hero">
    <h1>{_safe(policy.get("name"))}</h1>
    <p>版本 {_safe(policy.get("version"))} · run_id {_safe(run.get("id"))}</p>
    <p>样本 {_safe(run.get("sample_id"))} · 切分 {_safe(config.get("split"))} · 生成时间 {_safe(run.get("created_at"))}</p>
  </section>

  <section class="grid">
    <div class="card"><div class="label">样本量</div><div class="value">{int(summary.get("total", 0)):,}</div></div>
    <div class="card"><div class="label">基准坏账率</div><div class="value">{_fmt_rate(summary.get("bad_rate"))}</div><div class="ci">{_fmt_interval(summary, "bad_rate")}</div></div>
    <div class="card"><div class="label">通过率</div><div class="value">{_fmt_rate(summary.get("approval_rate"))}</div><div class="ci">{_fmt_interval(summary, "approval_rate")}</div></div>
    <div class="card"><div class="label">剩余坏账率</div><div class="value">{_fmt_rate(summary.get("remaining_bad_rate"))}</div><div class="ci">{_fmt_interval(summary, "remaining_bad_rate")}</div></div>
    <div class="card"><div class="label">坏账捕获率</div><div class="value">{_fmt_rate(summary.get("bad_capture"))}</div><div class="ci">{_fmt_interval(summary, "bad_capture")}</div></div>
    <div class="card"><div class="label">阻断率</div><div class="value">{_fmt_rate(summary.get("block_rate"))}</div><div class="ci">{_fmt_interval(summary, "reject_rate")}</div></div>
    <div class="card"><div class="label">人工复核率</div><div class="value">{_fmt_rate(summary.get("manual_rate"))}</div><div class="ci">{_fmt_interval(summary, "manual_rate")}</div></div>
    <div class="card"><div class="label">剩余坏样本</div><div class="value">{int(summary.get("remaining_bad", 0)):,}</div></div>
    <div class="card"><div class="label">未知/未成熟标签</div><div class="value">{int(summary.get("unknown", 0)):,}</div></div>
  </section>

  <h2>决策分布</h2>
  <table><thead><tr><th>节点类型</th><th>样本数</th><th>占比</th><th>分布</th></tr></thead><tbody>{decision_rows}</tbody></table>

  <h2>规则节点效果</h2>
  <table><thead><tr><th>顺序</th><th>节点</th><th>名称</th><th>类型</th><th>命中样本</th><th>坏账率</th><th>lift</th><th>坏账捕获</th></tr></thead><tbody>{node_rows}</tbody></table>

  <h2>策略定义</h2>
  <table><thead><tr><th>顺序</th><th>名称</th><th>类型</th><th>条件</th><th>原因码</th></tr></thead><tbody>{policy_nodes}</tbody></table>

  <p class="note">
    <span class="pill">标签定义</span> {_safe((manifest.get("label_spec") or {}).get("definition") or "Y=1：贷款后 12 个月内出现逾期 2 期及以上")}。
    <span class="pill">样本</span> {_safe(sample.get("start_date"))} 至 {_safe(sample.get("end_date"))}。
    本报告由 RiskFlow 根据正式回测结果生成。策略哈希：
    <code>{_safe(result.get("manifest", {}).get("policy_hash"))}</code>；
    样本哈希：<code>{_safe(result.get("manifest", {}).get("sample_sha256"))}</code>。
    引擎版本 <code>{_safe(manifest.get("engine_version"))}</code>；
    指标版本 <code>{_safe(manifest.get("metric_version"))}</code>；
    数据版本 <code>{_safe(manifest.get("dataset_version"))}</code>。
    规则条件、样本快照和运行配置均已随 run 固化，可用于评审和后续版本比较。
  </p>
</main>
</body>
</html>"""
