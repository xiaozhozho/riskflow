from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from ..enums import ResultKind, RuleType
from .groups import portfolio_groups_from_decisions
from .metrics import aggregate_portfolio, wilson_interval

# Explicit dispatch maps replace dynamic getattr string construction
_DISPATCH_DATA = {
    "param": "__stat_param_data__",
    "root": "__stat_root_data__",
    "reject": "__stat_reject_data__",
    "accept": "__stat_accept_data__",
    "manual": "__stat_manual_data__",
    "block": "__stat_block_data__",
    "portfolio": "__stat_portfolio_data__",
}

_DISPATCH_EDATA = {
    "reject": "__stat_reject_edata__",
    "accept": "__stat_accept_edata__",
    "manual": "__stat_manual_edata__",
    "block": "__stat_block_edata__",
}

_DISPATCH_ECHART = {
    "reject": "__stat_reject_echart__",
    "accept": "__stat_accept_echart__",
    "manual": "__stat_manual_echart__",
    "block": "__stat_block_echart__",
}


def _normalize_kind(type: object) -> str:
    """Normalize a RuleType/ResultKind/string into a result-kind string."""
    if isinstance(type, ResultKind):
        return type.value
    if isinstance(type, RuleType):
        return type.value
    if isinstance(type, str):
        return type.strip().lower()
    raise ValueError(
        f"Unknown RuleResult type: '{type}'. Supported types: {sorted(_DISPATCH_DATA)}"
    )


@dataclass(frozen=True)
class NodeMetrics:
    """Typed per-node metrics with a Wilson interval on the bad rate."""

    node_id: str
    tag: object
    type: str
    expr: object
    sql: object
    total: int
    bad: int
    good: int
    risk: float
    lift: float
    match_rate: float
    call_rate: float
    reliable: bool
    ci_low: float
    ci_high: float


@dataclass(frozen=True)
class PortfolioSummary:
    """Decisions-based portfolio summary; rates sum to 1."""

    total: int
    bad: int
    good: int
    benchmark_risk: float
    approve_rate: float
    reject_rate: float
    manual_rate: float
    block_rate: float
    bad_capture: float
    remaining_total: int
    remaining_bad: int
    remaining_risk: float
    risk_reduction: float
    ci_low: float
    ci_high: float


class Result:
    """Holds all computed result views for a strategy run."""

    def __init__(self, strategy):
        self.strategy = strategy
        self.param: RuleResult | None = None
        self.root: RuleResult | None = None
        self.reject: RuleResult | None = None
        self.accept: RuleResult | None = None
        self.manual: RuleResult | None = None
        self.block: RuleResult | None = None
        self.portfolio: RuleResult | None = None

    def summary(self) -> PortfolioSummary:
        """Return the typed portfolio summary (requires stat())."""
        if self.portfolio is None:
            raise AttributeError("Result.portfolio not computed; call Strategy.stat() first.")
        if self.portfolio.status != 1:
            self.portfolio.init()
        return PortfolioSummary(**self.portfolio.data)

    def to_node_metrics(self) -> list[NodeMetrics]:
        """Return typed per-node metrics for every non-root node."""
        metrics = []
        for node in sorted(self.strategy.all_nodes(), key=lambda item: str(item.identifier)):
            if node.identifier == 0:
                continue
            stats = node.stats
            total = int(stats.get("total") or 0)
            bad = int(stats.get("bad") or 0)
            ci_low, ci_high = wilson_interval(bad, total)
            metrics.append(
                NodeMetrics(
                    node_id=f"{node.identifier}",
                    tag=node.tag,
                    type=str(node.type.value if isinstance(node.type, RuleType) else node.type),
                    expr=node.expr,
                    sql=node.sql,
                    total=total,
                    bad=bad,
                    good=int(stats.get("good") or 0),
                    risk=float(stats.get("risk") or 0.0),
                    lift=float(stats.get("lift_benchmark") or 0.0),
                    match_rate=float(stats.get("match_rate") or 0.0),
                    call_rate=float(stats.get("call_rate") or 0.0),
                    reliable=bool(stats.get("reliable", False)),
                    ci_low=ci_low,
                    ci_high=ci_high,
                )
            )
        return metrics

    def to_frame(self) -> pd.DataFrame:
        """Return a long-format frame with one row per rule node and its metrics.

        The frame carries the strategy identity and the data fingerprint, so a run
        can be archived and compared later. Nodes that have not been executed keep
        ``None`` metrics instead of raising.
        """
        strategy = self.strategy
        columns = [
            "strategy",
            "version",
            "author",
            "create_time",
            "run_time",
            "fingerprint",
            "node_id",
            "node_tag",
            "node_type",
            "node_expr",
            "node_sql",
            "node_total",
            "node_bad",
            "node_good",
            "node_risk",
            "node_lift_benchmark",
            "node_match_rate",
            "node_call_rate",
            "node_reliable",
            "ci_low",
            "ci_high",
        ]
        digest = strategy.fingerprint()
        rows = []
        for node in sorted(strategy.all_nodes(), key=lambda item: str(item.identifier)):
            if node.identifier == 0:
                continue
            stats = node.stats
            total = stats.get("total")
            bad = stats.get("bad")
            if isinstance(total, (int, float)) and isinstance(bad, (int, float)):
                ci_low, ci_high = wilson_interval(int(bad), int(total))
            else:
                ci_low = ci_high = None
            rows.append(
                {
                    "strategy": strategy.name,
                    "version": strategy.version,
                    "author": strategy.author,
                    "create_time": strategy.create_time,
                    "run_time": strategy.__dict__.get("run_time"),
                    "fingerprint": digest,
                    "node_id": f"{node.identifier}",
                    "node_tag": node.tag,
                    "node_type": str(
                        node.type.value if isinstance(node.type, RuleType) else node.type
                    ),
                    "node_expr": node.expr,
                    "node_sql": node.sql,
                    "node_total": total,
                    "node_bad": bad,
                    "node_good": stats.get("good"),
                    "node_risk": stats.get("risk"),
                    "node_lift_benchmark": stats.get("lift_benchmark"),
                    "node_match_rate": stats.get("match_rate"),
                    "node_call_rate": stats.get("call_rate"),
                    "node_reliable": stats.get("reliable"),
                    "ci_low": ci_low,
                    "ci_high": ci_high,
                }
            )
        return pd.DataFrame(rows, columns=columns)


class RuleResult:
    """Computed metrics and charts for one rule-result category.

    Computation is deferred: call ``init()`` after construction.
    """

    def __init__(self, strategy, type: str = "reject"):
        self.strategy = strategy
        self.type = _normalize_kind(type)
        self.data = None
        self.edata = None
        self.echarts = None
        self.status = 0

    def init(self, include_charts: bool = True):
        """Compute result data and optional chart data.

        Idempotent: calling again after the first computation is a no-op.
        Args:
            include_charts: when False, only compute ``data`` and leave
                ``edata``/``echarts`` empty for headless batch runs.
        """
        if self.status == 1:
            return 1

        data_method_name = _DISPATCH_DATA.get(self.type)
        if data_method_name is None:
            raise ValueError(
                f"Unknown RuleResult type: '{self.type}'. "
                f"Supported types: {sorted(_DISPATCH_DATA)}"
            )
        self.data = getattr(self, data_method_name)()

        if self.type in _DISPATCH_ECHART and include_charts:
            self.edata = getattr(self, _DISPATCH_EDATA[self.type])()
            self.echarts = getattr(self, _DISPATCH_ECHART[self.type])()
        else:
            self.edata = None
            self.echarts = () if self.type in _DISPATCH_ECHART else None

        self.status = 1
        return 1

    def __stat_rule_data__(self, type: Literal["block", "reject", "accept", "manual"] = "reject"):
        """Aggregate metrics across rule nodes of one type."""
        stats = dict()
        stats["node_num"] = self.strategy.get_nodes_or_stats(type=type, key=None, func=len)
        stats["total"] = self.strategy.get_nodes_or_stats(type=type, key="total", func=sum)
        stats["bad"] = self.strategy.get_nodes_or_stats(type=type, key="bad", func=sum)

        if stats["total"] > 0:
            stats["risk"] = stats["bad"] / stats["total"]
            stats["lift"] = stats["risk"] / self.strategy.root.stats["risk"]
            stats["match_rate"] = stats["total"] / self.strategy.root.stats["total"]
            stats["call_rate"] = stats["bad"] / self.strategy.root.stats["bad"]
            stats["risk_change_rate"] = (stats["risk"] / self.strategy.root.stats["risk"]) - 1
            stats["ordered"] = sorted(
                self.strategy.get_nodes_or_stats(type=type),
                key=lambda node: node.stats["risk"],
                reverse=True,
            )
        else:
            stats["risk"] = 0.0
            stats["lift"] = 0.0
            stats["match_rate"] = 0.0
            stats["call_rate"] = 0.0
            stats["risk_change_rate"] = -1.0
            stats["ordered"] = []

        return stats

    def __stat_rule_edata__(self, type: Literal["block", "reject", "accept", "manual"] = "reject"):
        """Build per-node metric data used by visual reports."""
        node_id = [f"{n.identifier}" for n in self.strategy.get_nodes_or_stats(type=type)]
        node_reliable = self.strategy.get_nodes_or_stats(type=type, key="reliable")

        node_bad = self.strategy.get_nodes_or_stats(type=type, key="bad")
        node_total = self.strategy.get_nodes_or_stats(type=type, key="total")
        node_risk = self.strategy.get_nodes_or_stats(type=type, key="risk")
        node_lift = self.strategy.get_nodes_or_stats(type=type, key="lift_benchmark")
        node_match_rate = self.strategy.get_nodes_or_stats(type=type, key="match_rate")
        node_call_rate = self.strategy.get_nodes_or_stats(type=type, key="call_rate")

        node_cumsum_bad = self.strategy.get_nodes_or_stats(type=type, key="bad", func=np.cumsum)
        node_cumsum_total = self.strategy.get_nodes_or_stats(type=type, key="total", func=np.cumsum)
        node_cumsum_risk = np.divide(
            node_cumsum_bad,
            node_cumsum_total,
            out=np.zeros_like(node_cumsum_bad, dtype=float),
            where=np.asarray(node_cumsum_total) > 0,
        )
        node_cumsum_match_rate = node_cumsum_total / self.strategy.root.stats["total"]
        node_cumsum_lift = node_cumsum_risk / self.strategy.root.stats["risk"]
        node_cumsum_call_rate = node_cumsum_bad / self.strategy.root.stats["bad"]

        edata = pd.DataFrame(
            {
                "node_id": node_id,
                "node_reliable": node_reliable,
                "node_bad": node_bad,
                "node_total": node_total,
                "node_risk": node_risk,
                "node_lift": node_lift,
                "node_match_rate": node_match_rate,
                "node_call_rate": node_call_rate,
                "node_cumsum_bad": node_cumsum_bad,
                "node_cumsum_total": node_cumsum_total,
                "node_cumsum_risk": node_cumsum_risk,
                "node_cumsum_lift": node_cumsum_lift,
                "node_cumsum_match_rate": node_cumsum_match_rate,
                "node_cumsum_call_rate": node_cumsum_call_rate,
            }
        )
        return edata

    def __require_edata__(self) -> pd.DataFrame:
        """Return computed node chart data, raising when init() has not run."""
        if self.edata is None:
            raise AttributeError("RuleResult.edata not computed; call init() first.")
        return self.edata

    def __stat_rule_echart__(self):
        """Create chart objects for node-level and cumulative metrics."""
        from ..viz.charts import ELine

        edata = self.__require_edata__()
        edata1 = edata.get(
            ["node_id", "node_risk", "node_lift", "node_match_rate", "node_call_rate"]
        )
        edata2 = edata.get(
            [
                "node_id",
                "node_cumsum_risk",
                "node_cumsum_lift",
                "node_cumsum_match_rate",
                "node_cumsum_call_rate",
            ]
        )
        assert edata1 is not None
        edata1.columns = ["node", "risk", "lift", "match rate", "call rate"]
        assert edata2 is not None
        edata2.columns = ["node", "cum risk", "cum lift", "cum match rate", "cum call rate"]
        eline1 = ELine(
            data=edata1,
            title=f"{self.type.capitalize()} Node",
            subtitle="stat node effect",
            benchmark=self.strategy.root.stats["risk"],
            x_name="Node",
            y_name="Y",
        )
        eline2 = ELine(
            data=edata2,
            title=f"{self.type.capitalize()} Node",
            subtitle="stat cumsum effect",
            benchmark=self.strategy.root.stats["risk"],
            x_name="Node",
            y_name="Y",
        )
        return eline1, eline2

    def __stat_param_data__(self):
        """Return strategy identity and runtime metadata."""
        stats = dict()
        stats["name"] = self.strategy.name
        stats["version"] = self.strategy.version
        stats["author"] = self.strategy.author
        stats["run_time"] = self.strategy.__dict__["run_time"]
        stats["create_time"] = self.strategy.create_time.strftime("%Y-%m-%d %H:%M:%S")
        stats["txt"] = self.strategy.txt
        return stats

    def __stat_root_data__(self):
        """Return root-sample metrics."""
        stats = dict()
        stats["total"] = self.strategy.root.stats["total"]
        stats["bad"] = self.strategy.root.stats["bad"]
        stats["good"] = self.strategy.root.stats["good"]
        stats["missing"] = stats["total"] - stats["good"] - stats["bad"]
        stats["benchmark"] = f"{self.strategy.root.stats['risk']:.2%}"
        return stats

    def __stat_reject_data__(self):
        """Return aggregate reject-node metrics."""
        stats = self.__stat_rule_data__(type="reject")
        stats["top5"] = sorted(
            self.strategy.get_nodes_or_stats(type="reject"),
            key=lambda node: node.stats["match_rate"],
            reverse=True,
        )[:5]
        return stats

    def __stat_accept_data__(self):
        """Return aggregate accept-node metrics."""
        return self.__stat_rule_data__(type="accept")

    def __stat_manual_data__(self):
        """Return aggregate manual-review-node metrics."""
        return self.__stat_rule_data__(type="manual")

    def __stat_block_data__(self):
        """Return aggregate block-node metrics."""
        return self.__stat_rule_data__(type="block")

    def __stat_portfolio_data__(self):
        """Return decisions-based portfolio metrics."""
        strategy = self.strategy
        if strategy.status == 0:
            raise AttributeError("The strategy has not been fully executed.")
        metadata = strategy.metadata
        keys = [metadata.by] if isinstance(metadata.by, str) else list(metadata.by)
        groups = portfolio_groups_from_decisions(
            strategy.decisions(), metadata.data, keys, metadata.target, metadata.bad
        )
        root = strategy.root.stats
        return aggregate_portfolio(root["total"], root["bad"], groups)

    def __stat_reject_edata__(self):
        """Return reject-node chart data including remaining portfolio metrics."""
        edata = self.__stat_rule_edata__(type="reject")
        edata["cumsum_remain_bad"] = self.strategy.root.stats["bad"] - edata["node_cumsum_bad"]
        edata["cumsum_remain_total"] = (
            self.strategy.root.stats["total"] - edata["node_cumsum_total"]
        )
        edata["cumsum_remain_risk"] = edata["cumsum_remain_bad"] / edata["cumsum_remain_total"]
        edata["cumsum_remain_lift"] = edata["cumsum_remain_risk"] / self.strategy.root.stats["risk"]
        edata["cumsum_remain_match_rate"] = (
            edata["cumsum_remain_total"] / self.strategy.root.stats["total"]
        )
        edata["cumsum_remain_call_rate"] = (
            edata["cumsum_remain_bad"] / self.strategy.root.stats["bad"]
        )
        return edata.map(self.__round_float)

    def __stat_accept_edata__(self):
        edata = self.__stat_rule_edata__(type="accept")
        return edata.map(self.__round_float)

    def __stat_manual_edata__(self):
        edata = self.__stat_rule_edata__(type="manual")
        return edata.map(self.__round_float)

    def __stat_block_edata__(self):
        edata = self.__stat_rule_edata__(type="block")
        return edata.map(self.__round_float)

    @staticmethod
    def __round_float(num):
        if isinstance(num, float):
            return round(num, 4)
        return num

    def __stat_reject_echart__(self):
        """Create reject-node charts."""
        from ..viz.charts import ELine

        eline1, eline2 = self.__stat_rule_echart__()
        edata3 = self.__require_edata__().get(
            [
                "node_id",
                "cumsum_remain_risk",
                "cumsum_remain_lift",
                "cumsum_remain_match_rate",
                "cumsum_remain_call_rate",
            ]
        )
        assert edata3 is not None
        edata3.columns = ["node", "cum risk", "cum lift", "cum match rate", "cum call rate"]
        eline3 = ELine(
            data=edata3,
            title=f"{self.type.capitalize()} Node",
            subtitle="stat remain node",
            benchmark=self.strategy.root.stats["risk"],
            x_name="Node",
            y_name="Y",
        )
        return eline1, eline2, eline3

    def __stat_accept_echart__(self):
        """Create accept-node charts."""
        return self.__stat_rule_echart__()

    def __stat_manual_echart__(self):
        """Create manual-review-node charts."""
        return self.__stat_rule_echart__()

    def __stat_block_echart__(self):
        """Create block-node charts."""
        return self.__stat_rule_echart__()
