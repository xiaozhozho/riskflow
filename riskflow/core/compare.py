"""Champion-challenger comparison: swap matrix plus portfolio deltas."""

from __future__ import annotations

import pandas as pd

_PASSED = ("accept", "root")


def _outcome(decisions: pd.DataFrame) -> pd.Series:
    """Map decisions attribution to a binary pass/intercept outcome."""
    return decisions["rule_type"].isin(_PASSED).map({True: "pass", False: "intercept"})


def compare_strategies(a, b) -> dict:
    """Compare two executed strategies built on the same sample.

    Returns the swap confusion matrix (a-outcome x b-outcome), the portfolio
    delta (b minus a) for headline rates, and disagreement counts.
    """
    if a.status == 0 or b.status == 0:
        raise AttributeError("Both strategies must be executed before comparison.")
    if len(a.metadata.data) != len(b.metadata.data):
        raise ValueError("compare_strategies requires the same sample size.")
    keys = [a.metadata.by] if isinstance(a.metadata.by, str) else list(a.metadata.by)
    left = a.decisions()[keys].copy()
    left["a_outcome"] = _outcome(a.decisions())
    right = b.decisions()[keys].copy()
    right["b_outcome"] = _outcome(b.decisions())
    merged = left.merge(right, on=keys, how="inner")
    if len(merged) != len(left):
        raise ValueError("compare_strategies requires identical join keys.")
    confusion = pd.crosstab(merged["a_outcome"], merged["b_outcome"])
    for outcome in ("pass", "intercept"):
        if outcome not in confusion.index:
            confusion.loc[outcome] = 0
        if outcome not in confusion.columns:
            confusion[outcome] = 0
    confusion = confusion.loc[["pass", "intercept"], ["pass", "intercept"]]
    a_sum, b_sum = a.portfolio_summary(), b.portfolio_summary()
    delta = {
        "reject_rate": b_sum.reject_rate - a_sum.reject_rate,
        "approve_rate": b_sum.approve_rate - a_sum.approve_rate,
        "bad_capture": b_sum.bad_capture - a_sum.bad_capture,
        "remaining_risk": b_sum.remaining_risk - a_sum.remaining_risk,
    }
    return {
        "confusion": confusion,
        "delta": delta,
        "only_a": int(
            (
                (merged["a_outcome"] != merged["b_outcome"]) & (merged["a_outcome"] == "intercept")
            ).sum()
        ),
        "only_b": int(
            (
                (merged["a_outcome"] != merged["b_outcome"]) & (merged["b_outcome"] == "intercept")
            ).sum()
        ),
        "a_summary": a_sum,
        "b_summary": b_sum,
    }
