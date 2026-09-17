"""Model evaluation: KS/AUC/Gini/PR/Brier and calibration (sklearn + pandas)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def _check_inputs(y_true, scores) -> tuple[np.ndarray, np.ndarray]:
    """Validate binary labels and aligned scores."""
    y = np.asarray(y_true)
    s = np.asarray(scores, dtype=float)
    if y.shape != s.shape:
        raise ValueError("y_true and scores must have the same shape.")
    if y.size == 0:
        raise ValueError("classification metrics require non-empty inputs.")
    if set(np.unique(y)) - {0, 1}:
        raise ValueError("classification metrics require binary 0/1 labels.")
    if len(np.unique(y)) < 2:
        raise ValueError("classification metrics require both classes present.")
    if not np.all(np.isfinite(s)):
        raise ValueError("scores must be finite.")
    return y, s


def classification_metrics(y_true, scores) -> dict:
    """Return KS/AUC/Gini/PR-AUC/Brier for binary labels and scores."""
    from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve

    y, s = _check_inputs(y_true, scores)
    fpr, tpr, _ = roc_curve(y, s)
    auc = float(roc_auc_score(y, s))
    return {
        "ks": float(np.abs(tpr - fpr).max()),
        "auc": auc,
        "gini": float(2.0 * auc - 1.0),
        "pr_auc": float(average_precision_score(y, s)),
        "brier": float(np.mean((s.clip(0, 1) - y) ** 2)),
        "n": int(y.size),
        "bad_rate": float(y.mean()),
    }


def calibration_table(y_true, scores, n_bins: int = 10) -> pd.DataFrame:
    """Bucket scores into quantiles with predicted vs empirical rates."""
    y, s = _check_inputs(y_true, scores)
    if n_bins < 2:
        raise ValueError("calibration_table requires n_bins >= 2.")
    frame = pd.DataFrame({"score": s, "y": y})
    try:
        frame["bin"] = pd.qcut(frame["score"], q=n_bins, duplicates="drop")
    except (ValueError, TypeError):
        frame["bin"] = pd.cut(frame["score"], bins=n_bins)
    grouped = frame.groupby("bin", observed=True).agg(
        total=("y", "size"), bad=("y", "sum"), mean_score=("score", "mean")
    )
    grouped["empirical_rate"] = grouped["bad"] / grouped["total"]
    return grouped.reset_index()
