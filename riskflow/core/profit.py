"""Cutoff and profit tradeoff: approval/bad-rate curves over score thresholds."""

from __future__ import annotations

import numpy as np
import pandas as pd


def cutoff_scan(
    y_true,
    scores,
    thresholds: list[float],
    lgd: float = 0.6,
    ead: float = 1.0,
    revenue_per_good: float = 0.1,
) -> pd.DataFrame:
    """Scan approval cutoffs (approve when score >= threshold) with profit math.

    Profit per cutoff = approved_good * revenue_per_good - approved_bad * lgd * ead.
    """
    y = np.asarray(y_true)
    s = np.asarray(scores, dtype=float)
    if y.shape != s.shape:
        raise ValueError("y_true and scores must have the same shape.")
    if not list(thresholds):
        raise ValueError("cutoff_scan requires at least one threshold.")
    if set(np.unique(y)) - {0, 1}:
        raise ValueError("cutoff_scan requires binary 0/1 labels.")
    rows = []
    for threshold in sorted(thresholds):
        approved = s >= threshold
        total = int(approved.sum())
        bad = int((y[approved] == 1).sum())
        good = total - bad
        rows.append(
            {
                "threshold": threshold,
                "approval_rate": total / len(y),
                "approved": total,
                "bad_rate": (bad / total) if total else 0.0,
                "profit": good * revenue_per_good - bad * lgd * ead,
            }
        )
    return pd.DataFrame(
        rows, columns=["threshold", "approval_rate", "approved", "bad_rate", "profit"]
    )


def best_cutoff(
    y_true,
    scores,
    thresholds: list[float],
    min_approval: float = 0.0,
    **kwargs,
) -> dict:
    """Pick the profit-maximizing cutoff honoring a minimum approval rate."""
    curve = cutoff_scan(y_true, scores, thresholds, **kwargs)
    feasible = curve[curve["approval_rate"] >= min_approval]
    if feasible.empty:
        raise ValueError("best_cutoff found no cutoff meeting min_approval.")
    row = feasible.loc[feasible["profit"].idxmax()]
    return {
        "threshold": row["threshold"],
        "approval_rate": float(row["approval_rate"]),
        "approved": int(row["approved"]),
        "bad_rate": float(row["bad_rate"]),
        "profit": float(row["profit"]),
    }
