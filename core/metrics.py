"""Pure portfolio math shared by Result and Strategy (no viz imports)."""

import math


def safe_div(num: float, den: float, default: float = 0.0) -> float:
    """Divide safely, returning ``default`` on zero denominator."""
    try:
        if den is None or den == 0:
            return default
        return num / den
    except (TypeError, ZeroDivisionError):
        return default


def wilson_interval(bad: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a bad rate."""
    if total is None or total <= 0:
        return (0.0, 0.0)
    bad = max(0, min(bad, total))
    p = bad / total
    denom = 1.0 + z * z / total
    center = p + z * z / (2.0 * total)
    margin = z * math.sqrt(p * (1.0 - p) / total + z * z / (4.0 * total * total))
    low = max(0.0, (center - margin) / denom)
    high = min(1.0, (center + margin) / denom)
    return (low, high)


def aggregate_portfolio(
    root_total: int,
    root_bad: int,
    groups: dict[str, tuple[int, int]],
) -> dict:
    """Aggregate a decisions-based portfolio into rates and remaining risk.

    Args:
        root_total: total root samples.
        root_bad: total root bads.
        groups: mapping of rule_type -> (total, bad) from decisions attribution,
            expected keys among reject/manual/block/accept/root(remaining).
    """
    root_total = int(root_total or 0)
    root_bad = int(root_bad or 0)
    root_risk = safe_div(root_bad, root_total)
    get = lambda key: groups.get(key, (0, 0))

    reject_total, reject_bad = (int(get("reject")[0]), int(get("reject")[1]))
    manual_total, manual_bad = (int(get("manual")[0]), int(get("manual")[1]))
    block_total, block_bad = (int(get("block")[0]), int(get("block")[1]))
    accept_total, accept_bad = (int(get("accept")[0]), int(get("accept")[1]))
    remain_total, remain_bad = (int(get("root")[0]), int(get("root")[1]))

    intercepted_bad = reject_bad + manual_bad + block_bad
    remaining_total = remain_total + accept_total
    remaining_bad = remain_bad + accept_bad
    remaining_risk = safe_div(remaining_bad, remaining_total)
    ci_low, ci_high = wilson_interval(remaining_bad, remaining_total)

    return {
        "total": root_total,
        "bad": root_bad,
        "good": root_total - root_bad,
        "benchmark_risk": root_risk,
        "approve_rate": safe_div(remaining_total, root_total),
        "reject_rate": safe_div(reject_total, root_total),
        "manual_rate": safe_div(manual_total, root_total),
        "block_rate": safe_div(block_total, root_total),
        "bad_capture": safe_div(intercepted_bad, root_bad),
        "remaining_total": remaining_total,
        "remaining_bad": remaining_bad,
        "remaining_risk": remaining_risk,
        "risk_reduction": safe_div(root_risk - remaining_risk, root_risk),
        "ci_low": ci_low,
        "ci_high": ci_high,
    }
