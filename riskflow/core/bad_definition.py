"""Configurable bad definitions for credit-risk backtesting (DPD/MOB based)."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class BadDefinition:
    """Define a bad label from DPD/MOB columns or reuse an existing target column.

    Either ``target_col`` (reuse) or ``dpd_col`` (derive) must be set.
    Derivation rule: ``bad`` when ``dpd >= dpd_threshold`` and, when ``mob_col``
    is set, ``mob <= mob_window`` (performance window); otherwise ``good``.
    Rows failing the window or listed in ``exclude_expr`` get ``None`` (immature
    or out of scope) instead of a label.
    """

    name: str
    target_col: str = ""
    dpd_col: str = ""
    mob_col: str = ""
    dpd_threshold: int = 30
    mob_window: int = 0
    good: int = 0
    bad: int = 1
    exclude_expr: str = ""

    def apply(self, df: pd.DataFrame) -> pd.Series:
        """Apply this definition to a frame, returning a good/bad/None series."""
        if self.target_col:
            if self.target_col not in df.columns:
                raise ValueError(f"BadDefinition {self.name!r} missing column {self.target_col!r}.")
            series = df[self.target_col].where(
                df[self.target_col].isin([self.good, self.bad]), None
            )
        else:
            if not self.dpd_col:
                raise ValueError(f"BadDefinition {self.name!r} needs target_col or dpd_col.")
            if self.dpd_col not in df.columns:
                raise ValueError(f"BadDefinition {self.name!r} missing column {self.dpd_col!r}.")
            is_bad = df[self.dpd_col] >= self.dpd_threshold
            label = is_bad.map({True: self.bad, False: self.good})
            if self.mob_col:
                if self.mob_col not in df.columns:
                    raise ValueError(
                        f"BadDefinition {self.name!r} missing column {self.mob_col!r}."
                    )
                if self.mob_window and self.mob_window > 0:
                    immature = df[self.mob_col] > self.mob_window
                    label = label.where(~immature, None)
            series = label
        if self.exclude_expr:
            try:
                excluded = df.eval(self.exclude_expr)
            except Exception as error:
                raise ValueError(
                    f"BadDefinition {self.name!r} bad exclude_expr: {error}"
                ) from error
            series = series.where(~excluded.fillna(False).astype(bool), None)
        series.name = self.name
        return series


def apply_multi(df: pd.DataFrame, definitions: list[BadDefinition]) -> pd.DataFrame:
    """Apply several bad definitions at once, one column per definition."""
    if not definitions:
        raise ValueError("apply_multi requires at least one BadDefinition.")
    return pd.DataFrame({spec.name: spec.apply(df) for spec in definitions})
