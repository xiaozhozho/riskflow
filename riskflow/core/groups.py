"""Pure portfolio group builder (pandas only, no strategy import)."""

from __future__ import annotations


def portfolio_groups_from_decisions(decisions, data, by_keys: list[str], target: str, bad=1):
    """Build {rule_type: (total, bad)} groups from a decisions frame.

    Args:
        decisions: frame with ``rule_id``/``rule_type`` plus ``by_keys`` columns.
        data: sample frame with ``by_keys`` and ``target`` columns.
        by_keys: join keys identifying a sample row.
        target: bad-indicator column name.
        bad: value in ``target`` counting as bad.
    """
    if decisions is None or decisions.empty:
        return {}
    if not by_keys:
        raise ValueError("portfolio groups require non-empty by_keys.")
    missing = [key for key in by_keys if key not in decisions.columns or key not in data.columns]
    if missing:
        raise ValueError(f"portfolio groups missing join keys: {missing}.")
    if target not in data.columns:
        raise ValueError(f"portfolio groups missing target column {target!r}.")

    keys = list(by_keys)
    merged = decisions.merge(data[keys + [target]], on=keys, how="left")
    # Unknown/non-binary labels are not evidence of a good customer. Keep
    # them out of the risk denominator until their maturity is known.
    merged = merged[merged[target].isin([0, bad])]
    merged["_is_bad"] = (merged[target] == bad).astype(int)
    grouped = merged.groupby("rule_type").agg(total=("_is_bad", "size"), bad=("_is_bad", "sum"))
    return {str(rule): (int(row["total"]), int(row["bad"])) for rule, row in grouped.iterrows()}
