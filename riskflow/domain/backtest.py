"""Backtest request and result value objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class BacktestConfig:
    """Runtime settings for one policy backtest."""

    split: str = "all"
    manual_resolution: str = "separate"
    target: str = "Y"
    key: str = "customer_id"
    min_sample: int = 30

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible config."""
        return {
            "split": self.split,
            "manual_resolution": self.manual_resolution,
            "target": self.target,
            "key": self.key,
            "min_sample": self.min_sample,
        }


@dataclass
class BacktestResult:
    """The stable read model produced by the deterministic engine."""

    summary: dict[str, Any]
    node_metrics: list[dict[str, Any]]
    tree: dict[str, Any]
    charts: dict[str, Any]
    config: dict[str, Any]
    sample: dict[str, Any]
    decision_counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible result."""
        return {
            "summary": self.summary,
            "node_metrics": self.node_metrics,
            "tree": self.tree,
            "charts": self.charts,
            "config": self.config,
            "sample": self.sample,
            "decision_counts": self.decision_counts,
        }
