"""Sample and time-window value objects."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SampleSpec:
    """The stable identity and target semantics of one backtest sample."""

    sample_id: str
    target: str = "Y"
    key: str = "customer_id"
    performance_window_months: int = 12
    default_split: str = "all"
