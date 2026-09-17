"""Segment breakdowns: risk metrics sliced by categorical dimensions."""

from __future__ import annotations

import pandas as pd


def segment_report(
    df: pd.DataFrame, segment_cols: list[str], target: str, bad=1
) -> pd.DataFrame:
    """Report total/bad/risk/lift/match_rate per segment combination.

    Segments are sorted by risk descending so the riskiest slice tops the page.
    """
    if not segment_cols:
        raise ValueError("segment_report requires at least one segment column.")
    missing = [col for col in [*segment_cols, target] if col not in df.columns]
    if missing:
        raise ValueError(f"segment_report missing columns: {missing}.")
    benchmark = (df[target] == bad).mean()
    grouped = df.groupby(list(segment_cols), observed=True).agg(
        total=(target, "size"), bad=(target, lambda s: (s == bad).sum())
    )
    grouped["good"] = grouped["total"] - grouped["bad"]
    grouped["risk"] = grouped["bad"] / grouped["total"]
    grouped["lift"] = grouped["risk"] / benchmark if benchmark else 0.0
    grouped["match_rate"] = grouped["total"] / len(df)
    return grouped.reset_index().sort_values("risk", ascending=False).reset_index(drop=True)
