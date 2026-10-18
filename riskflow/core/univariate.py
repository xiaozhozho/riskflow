"""Single-variable analysis: quantile binning, WOE/IV, KS, PSI (pandas only)."""

from __future__ import annotations

import numpy as np
import pandas as pd

_EPS = 1e-6


def _bin_series(values: pd.Series, n_bins: int) -> pd.Series:
    """Bin a series into at most ``n_bins`` ordered buckets."""
    if pd.api.types.is_numeric_dtype(values) and values.nunique() > n_bins:
        try:
            return pd.qcut(values, q=n_bins, duplicates="drop")
        except (ValueError, TypeError):
            pass
    return (
        values.astype("category") if not isinstance(values.dtype, pd.CategoricalDtype) else values
    )


def woe_iv_table(df: pd.DataFrame, x: str, y: str, n_bins: int = 10) -> pd.DataFrame:
    """Build a WOE/IV table for one feature against a binary target.

    Returns a frame with ``bin/total/bad/good/risk/woe/iv_contrib`` ordered by
    risk ascending; overall ``iv`` and ``ks`` are attached via ``attrs``.
    """
    if x not in df.columns:
        raise ValueError(f"woe_iv_table missing feature column {x!r}.")
    if y not in df.columns:
        raise ValueError(f"woe_iv_table missing target column {y!r}.")
    if n_bins < 2:
        raise ValueError("woe_iv_table requires n_bins >= 2.")
    work = df[[x, y]].dropna()
    if work.empty:
        raise ValueError("woe_iv_table got no non-missing rows.")
    values = set(work[y].unique())
    if not values <= {0, 1}:
        raise ValueError("woe_iv_table requires a binary 0/1 target.")

    bins = _bin_series(work[x], n_bins)
    grouped = work.assign(_bin=bins).groupby("_bin", observed=True)[y].agg(["count", "sum"])
    grouped.columns = ["total", "bad"]
    grouped["good"] = grouped["total"] - grouped["bad"]
    total_bad, total_good = grouped["bad"].sum(), grouped["good"].sum()
    if total_bad == 0 or total_good == 0:
        raise ValueError("woe_iv_table requires both good and bad samples.")
    grouped["bad_dist"] = (grouped["bad"] + _EPS) / (total_bad + _EPS * len(grouped))
    grouped["good_dist"] = (grouped["good"] + _EPS) / (total_good + _EPS * len(grouped))
    grouped["risk"] = grouped["bad"] / grouped["total"]
    grouped["woe"] = np.log(grouped["good_dist"] / grouped["bad_dist"])
    grouped["iv_contrib"] = (grouped["good_dist"] - grouped["bad_dist"]) * grouped["woe"]
    table = grouped.reset_index(names="bin").sort_values("risk").reset_index(drop=True)
    cum_bad = (table["bad"] / total_bad).cumsum()
    cum_good = (table["good"] / total_good).cumsum()
    table.attrs["iv"] = float(table["iv_contrib"].sum())
    table.attrs["ks"] = float((cum_bad - cum_good).abs().max())
    return table[["bin", "total", "bad", "good", "risk", "woe", "iv_contrib"]]


def psi_score(expected: pd.Series, actual: pd.Series, n_bins: int = 10) -> float:
    """Population stability index between expected and actual distributions."""
    exp = pd.Series(expected).dropna()
    act = pd.Series(actual).dropna()
    if exp.empty or act.empty:
        raise ValueError("psi_score requires non-empty series.")
    if pd.api.types.is_numeric_dtype(exp) and exp.nunique() > n_bins:
        try:
            breaks = pd.qcut(exp, q=n_bins, duplicates="drop", retbins=True)[1]
        except (ValueError, TypeError):
            breaks = None
        if breaks is not None and len(breaks) > 2:
            exp_bins = pd.cut(exp, bins=breaks, include_lowest=True).value_counts(normalize=True)
            act_bins = pd.cut(act, bins=breaks, include_lowest=True).value_counts(normalize=True)
            dist = pd.DataFrame({"e": exp_bins, "a": act_bins}).fillna(_EPS)
            dist["e"] = dist["e"].clip(lower=_EPS)
            dist["a"] = dist["a"].clip(lower=_EPS)
            return float(((dist["a"] - dist["e"]) * np.log(dist["a"] / dist["e"])).sum())
    exp_dist = exp.value_counts(normalize=True)
    act_dist = act.value_counts(normalize=True)
    dist = pd.DataFrame({"e": exp_dist, "a": act_dist}).fillna(_EPS)
    return float(((dist["a"] - dist["e"]) * np.log(dist["a"] / dist["e"])).sum())
