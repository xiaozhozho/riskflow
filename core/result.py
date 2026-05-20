import pandas as pd
import numpy as np
from typing import Literal
from ..viz.charts import ELine, EChart

# Explicit dispatch maps replace dynamic getattr string construction
_DISPATCH_DATA = {
    "param": "__stat_param_data__",
    "root": "__stat_root_data__",
    "reject": "__stat_reject_data__",
    "accept": "__stat_accept_data__",
    "manual": "__stat_manual_data__",
}

_DISPATCH_EDATA = {
    "reject": "__stat_reject_edata__",
    "accept": "__stat_accept_edata__",
    "manual": "__stat_manual_edata__",
}

_DISPATCH_ECHART = {
    "reject": "__stat_reject_echart__",
    "accept": "__stat_accept_echart__",
    "manual": "__stat_manual_echart__",
}


class Result:
    """Holds all computed result views for a strategy run."""

    def __init__(self, strategy):
        self.strategy = strategy
        self.param = None
        self.root = None
        self.reject = None
        self.accept = None
        self.manual = None


class RuleResult:
    """Computed metrics and charts for one rule-result category.

    Computation is deferred: call ``init()`` after construction.
    """

    def __init__(self, strategy, type: str = "reject"):
        self.strategy = strategy
        self.type = type
        self.data = None
        self.edata = None
        self.echarts = None
        self.status = 0

    def init(self):
        """Compute result data and optional chart data.

        Idempotent: calling again after the first computation is a no-op.
        """
        if self.status == 1:
            return 1

        data_method_name = _DISPATCH_DATA.get(self.type)
        if data_method_name is None:
            raise ValueError(
                f"Unknown RuleResult type: '{self.type}'. "
                f"Supported types: {list(_DISPATCH_DATA.keys())}"
            )
        self.data = getattr(self, data_method_name)()

        if self.type in _DISPATCH_ECHART:
            self.edata = getattr(self, _DISPATCH_EDATA[self.type])()
            self.echarts = getattr(self, _DISPATCH_ECHART[self.type])()
        else:
            self.edata = None
            self.echarts = None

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

        node_bad = self.strategy.get_nodes_or_stats(type=type, key="bad")
        node_total = self.strategy.get_nodes_or_stats(type=type, key="total")
        node_risk = self.strategy.get_nodes_or_stats(type=type, key="risk")
        node_lift = self.strategy.get_nodes_or_stats(type=type, key="lift_benchmark")
        node_match_rate = self.strategy.get_nodes_or_stats(type=type, key="match_rate")
        node_call_rate = self.strategy.get_nodes_or_stats(type=type, key="call_rate")

        node_cumsum_bad = self.strategy.get_nodes_or_stats(type=type, key="bad", func=np.cumsum)
        node_cumsum_total = self.strategy.get_nodes_or_stats(type=type, key="total", func=np.cumsum)
        node_cumsum_risk = node_cumsum_bad / node_cumsum_total
        node_cumsum_match_rate = node_cumsum_total / self.strategy.root.stats["total"]
        node_cumsum_lift = node_cumsum_risk / self.strategy.root.stats["risk"]
        node_cumsum_call_rate = node_cumsum_bad / self.strategy.root.stats["bad"]

        edata = pd.DataFrame(
            {
                "node_id": node_id,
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

    def __stat_rule_echart__(self):
        """Create chart objects for node-level and cumulative metrics."""
        edata1 = self.edata.get(
            ["node_id", "node_risk", "node_lift", "node_match_rate", "node_call_rate"]
        )
        edata2 = self.edata.get(
            [
                "node_id",
                "node_cumsum_risk",
                "node_cumsum_lift",
                "node_cumsum_match_rate",
                "node_cumsum_call_rate",
            ]
        )
        edata1.columns = ["node", "risk", "lift", "match rate", "call rate"]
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

    def __stat_reject_edata__(self):
        """Return reject-node chart data including remaining portfolio metrics."""
        edata = self.__stat_rule_edata__(type="reject")
        edata["cumsum_remain_bad"] = self.strategy.root.stats["bad"] - edata["node_cumsum_bad"]
        edata["cumsum_remain_total"] = (
            self.strategy.root.stats["total"] - edata["node_cumsum_total"]
        )
        edata["cumsum_remain_risk"] = edata["cumsum_remain_bad"] / edata["cumsum_remain_total"]
        edata["cumsum_remain_lift"] = (
            edata["cumsum_remain_risk"] / self.strategy.root.stats["risk"]
        )
        edata["cumsum_remain_match_rate"] = (
            edata["cumsum_remain_total"] / self.strategy.root.stats["total"]
        )
        edata["cumsum_remain_call_rate"] = (
            edata["cumsum_remain_bad"] / self.strategy.root.stats["bad"]
        )
        return edata.map(self.__round_float)

    def __stat_accept_edata__(self):
        edata = self.__stat_rule_edata__(type='accept')
        return edata.map(self.__round_float)

    def __stat_manual_edata__(self):
        edata = self.__stat_rule_edata__(type='manual')
        return edata.map(self.__round_float)

    @staticmethod
    def __round_float(num):
        if isinstance(num, float):
            return round(num, 4)
        return num

    def __stat_reject_echart__(self):
        """Create reject-node charts."""
        eline1, eline2 = self.__stat_rule_echart__()
        edata3 = self.edata.get(
            [
                "node_id",
                "cumsum_remain_risk",
                "cumsum_remain_lift",
                "cumsum_remain_match_rate",
                "cumsum_remain_call_rate",
            ]
        )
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
