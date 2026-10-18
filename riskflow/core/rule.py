from typing import Literal

import pandas as pd
from sklearn.tree import DecisionTreeClassifier
from tqdm import tqdm
from treelib.node import Node

from ..config import DEFAULT_NODE_COLOR, DEFAULT_NODE_WIDTH, MAX_PERCENT, MIN_SAMPLE
from ..enums import RuleType, coerce_rule_type
from ..utils.helpers import get_border_color, get_color_scale_rgb, set_text_hard


class Threshold:
    """Threshold scanner for evaluating feature cutoffs on a rule node."""

    def __init__(self, bins=30, sign=1):
        self.bins = bins
        self.sign = sign
        self.x = ""
        self.y = ""
        self.data: pd.DataFrame | None = None
        self.chart = None
        self.chart_data: pd.DataFrame | None = None

    def __require_data__(self) -> pd.DataFrame:
        """Return the prepared frame, raising when no feature has been fitted."""
        if self.data is None:
            raise AttributeError("Threshold not prepared: call fit(x, y) or pass x and y.")
        return self.data

    def plot(self):
        """Render the fitted threshold chart in a notebook."""
        if self.chart is None:
            if self.chart_data is None:
                raise AttributeError("Threshold not prepared: call fit(x, y) first.")
            from ..viz.charts import ELine

            self.chart = ELine(data=self.chart_data, title=f"{self.x}", subtitle="")
        self.chart.init().show()

    def stat(self, threshold, sign: int = 1):
        """Calculate risk and sample share at one threshold."""
        return self.__scan_row__(threshold, sign=sign)[:4]

    def __scan_row__(self, threshold, sign: int = 1):
        if sign > 0:
            expr = f"`{self.x}`>={threshold}"
        elif sign < 0:
            expr = f"`{self.x}`<={threshold}"
        else:
            raise ValueError("The param sign not be equal to zero!")

        data = self.__require_data__()
        stats = data.query(expr)[self.y].agg(["mean", "count"])
        return sign, threshold, stats["mean"], stats["count"] / len(data), int(stats["count"])

    def __scan_frame__(self, sign: int | None = None, progress: bool = False) -> pd.DataFrame:
        """Scan every candidate threshold and return one row of metrics per threshold."""
        sign = sign if sign is not None else self.sign
        rows = [
            self.__scan_row__(threshold, sign=sign)
            for threshold in tqdm(self.thresholds, ncols=60, colour="green", disable=not progress)
        ]
        data = pd.DataFrame(rows, columns=["sign", "threshold", "risk", "percent", "count"])
        data["bad"] = data["risk"] * data["count"]
        source = self.__require_data__()
        total_bad = source[self.y].sum()
        benchmark = source[self.y].mean()
        data["bad_capture"] = data["bad"] / total_bad if total_bad else 0.0
        data["lift"] = data["risk"] / benchmark if benchmark else 0.0
        return data

    @property
    def thresholds(self) -> list:
        """Return candidate thresholds for the configured feature.

        Thresholds are cut points strictly inside the observed range.
        """
        data = self.__require_data__()
        uniques = data[self.x].unique()
        start, end = data[self.x].min(), data[self.x].max()
        if len(uniques) >= self.bins:
            step = (end - start) / self.bins
            thresholds = [start + step * i for i in range(1, self.bins)]
        else:
            thresholds = sorted(uniques)[1:-1]
        return thresholds

    def fit(
        self,
        x: str,
        y: str,
        sign: int | None = None,
        progress: bool = False,
        with_chart: bool = True,
    ):
        """Fit threshold statistics for one feature and target.

        Args:
            with_chart: build the pyecharts ELine immediately. Pass False
                for headless batch runs; call plot() later to build it lazily.
        """
        sign = sign if sign is not None else self.sign
        self.x, self.y = x, y
        self.data = self.node.input.df().get([x, y])

        data = self.__scan_frame__(sign=sign, progress=progress)
        chart_data = data.get(["threshold", "risk", "percent"])
        chart_data.columns = ["Threshold", "Risk", "Percent"]
        self.chart_data = chart_data
        if with_chart:
            from ..viz.charts import ELine

            self.chart = ELine(data=chart_data, title=f"{self.x}", subtitle="")
        else:
            self.chart = None
        return self

    def best(
        self,
        x: str | None = None,
        y: str | None = None,
        sign: int | None = None,
        objective: Literal["risk", "lift", "bad_capture"] = "bad_capture",
        max_percent: float = MAX_PERCENT,
        min_sample: int = MIN_SAMPLE,
    ) -> dict | None:
        """Select the best threshold under sample-size and interception constraints.

        Args:
            objective: metric to maximize: ``risk``, ``lift`` or ``bad_capture``.
            max_percent: maximum share of samples the rule may intercept.
            min_sample: minimum number of intercepted samples for a sound estimate.

        Returns:
            The selected threshold with its metrics, or ``None`` when no candidate
            satisfies both constraints.
        """
        if objective not in ("risk", "lift", "bad_capture"):
            raise ValueError(
                f"Invalid objective: {objective}. Must be one of risk, lift, bad_capture."
            )
        if x is not None and y is not None:
            self.x, self.y = x, y
            self.data = self.node.input.df().get([x, y])
        if self.data is None:
            raise AttributeError("Threshold not prepared: call fit(x, y) or pass x and y.")

        data = self.__scan_frame__(sign=sign)
        feasible = data[(data["count"] >= min_sample) & (data["percent"] <= max_percent)]
        if feasible.empty:
            logger = getattr(getattr(getattr(self, "node", None), "tree", None), "logger", None)
            if logger is not None:
                logger.warning(
                    "No threshold satisfies min_sample=%s and max_percent=%s on '%s'.",
                    min_sample,
                    max_percent,
                    self.x,
                )
            return None

        row = feasible.loc[feasible[objective].idxmax()]
        return {
            "threshold": row["threshold"],
            "sign": int(row["sign"]),
            "objective": objective,
            "objective_value": row[objective],
            "risk": row["risk"],
            "lift": row["lift"],
            "count": int(row["count"]),
            "bad": row["bad"],
            "percent": row["percent"],
            "bad_capture": row["bad_capture"],
            "min_sample": min_sample,
            "max_percent": max_percent,
        }


class Rule(Node):
    """Executable risk strategy rule node."""

    def __init__(
        self,
        tag=None,
        identifier=None,
        expanded=True,
        data=None,
        tree=None,
        expr: str | None = None,
        sql: str | None = None,
        type: Literal["block", "reject", "accept", "manual"] | RuleType = "reject",
        **kwargs,
    ):
        super().__init__(tag, identifier, expanded, data)
        self.tag = tag if tag else (expr if expr else sql)
        self.tree = tree
        self.expr = expr
        self.sql = sql
        self.type = coerce_rule_type(type)
        self.input = None
        self.output = None
        self.reject = None
        self.block = None
        self.optb = None
        self.status = 0
        self.stats = dict()
        self.__dict__.update(kwargs)

    @property
    def previous(self):
        """Return the parent rule node."""
        return self.tree.parent(self.identifier)

    @property
    def nexts(self):
        """Return child rule nodes."""
        return self.tree.children(self.identifier)

    def add_rule(
        self,
        parent=None,
        tag=None,
        expr: str | None = None,
        sql: str | None = None,
        type: Literal["block", "reject", "accept", "manual"] | RuleType = "reject",
        **kwargs,
    ):
        """Add a rule node after this node and return the next chain node."""
        parent = parent if parent is not None else self.identifier
        identifier = max(self.tree.nids) + 1
        node = self.tree.create_node(
            tag=tag,
            identifier=identifier,
            parent=parent,
            expr=expr,
            sql=sql,
            type=type,
            **kwargs,
        )
        nxt = node if coerce_rule_type(node.type).is_intercept else self
        return nxt

    def set_threshold(self, threshold: Threshold):
        """Attach a threshold scanner to this node."""
        self.threshold = threshold
        threshold.node = self
        return threshold

    def set_optb(self, optb=None):
        """Attach an optional binning transformer to this node."""
        self.optb = optb
        return self

    def update(self, kwargs):
        """Replace column-name parameters with arrays from the node input."""
        for key in kwargs.keys():
            if key in ("x", "y", "z"):
                kwargs[key] = self.input[kwargs[key]].fetchnumpy()[kwargs[key]]
        return kwargs

    def fit(self, **kwargs):
        """Fit the attached optional binning transformer."""
        kwargs = self.update(kwargs)
        return self.optb.fit(**kwargs)

    def transform(self, **kwargs):
        """Transform data with the attached optional binning transformer."""
        kwargs = self.update(kwargs)
        return self.optb.transform(**kwargs)

    def fit_transform(self, **kwargs):
        """Fit and transform data with the attached optional binning transformer."""
        kwargs = self.update(kwargs)
        return self.optb.fit_transform(**kwargs)

    def detect(
        self,
        feature: list | None = None,
        target: str | None = None,
        class_name: list | None = None,
        model=None,
        **kwargs,
    ):
        """Discover candidate split rules with a decision tree."""
        try:
            import dtreeviz
        except ImportError as error:
            raise ImportError("Rule.detect() requires dtreeviz: pip install dtreeviz") from error
        model = model if model is not None else DecisionTreeClassifier(**kwargs)
        if feature is None:
            feature = self.input.columns
            feature.remove(target)

        x_train = self.input.df().get(feature)
        y_train = self.input[target].fetchnumpy()[target]
        model.fit(x_train, y_train)

        dtree = dtreeviz.model(
            model,
            X_train=x_train,
            y_train=y_train,
            feature_names=feature,
            target_name=target,
            class_names=class_name,
        )
        return dtree.view()

    def filter(self, expr: str | None = None):
        """Apply a DuckDB filter expression to the node input."""
        expr = expr if expr is not None else self.expr
        return self.input.filter(expr)

    def execute(self, sql: str | None = None):
        """Execute a SQL rule against the node input view."""
        sql = (sql if sql is not None else self.sql).replace("view", str(self.identifier))
        self.input.create(f"{self.identifier}")
        return self.tree.execute_sql(sql)

    def run(self):
        """Run this rule node and collect its statistics.

        Execution semantics (frozen by Scheme A): chain filtering in
        parent-first order. Each node reads ``previous.output``. REJECT
        and BLOCK nodes intercept their matched slice and pass the
        remainder downstream (``output = input EXCEPT matched``), so the
        order of intercept nodes is the strategy. ACCEPT/MANUAL nodes
        only filter (``output = matched``) and must be leaves.
        """
        if self.identifier == 0:
            self.input = self.output = self.tree.get_metaview()
            self.status = 1
        else:
            if self.previous.status == 1:
                self.input = self.previous.output
                kind = coerce_rule_type(self.type)
                if kind == RuleType.REJECT:
                    self.reject = self.__run__(self.expr, self.sql)
                    self.output = self.input.except_(self.reject)
                elif kind == RuleType.BLOCK:
                    self.block = self.__run__(self.expr, self.sql)
                    self.output = self.input.except_(self.block)
                else:
                    self.output = self.__run__(self.expr, self.sql)
                self.status = 1
            else:
                self.previous.run()
                self.run()

        self.status = self.__stat__()
        return self.status

    def __run__(self, expr: str | None = None, sql: str | None = None):
        if expr is not None:
            return self.filter(expr)
        elif sql is not None:
            return self.execute(sql)
        else:
            raise ValueError("Parameters expr and sql require at least one!")

    def __stat__(self):
        if self.status == 0:
            raise AttributeError(f"RuleNode(identifier={self.identifier}) not activated.")

        kind = coerce_rule_type(self.type)
        if kind == RuleType.REJECT:
            output = self.reject
        elif kind == RuleType.BLOCK:
            output = self.block
        else:
            output = self.output
        target = f'"{self.tree.get_metadata_target()}"'
        expr = (
            f"count(1) as total, "
            f"sum(case when {target} = 1 then 1 else 0 end) as bad, "
            f"sum(case when {target} = 0 then 1 else 0 end) as good, "
            f"sum(case when {target} is null or {target} not in (0, 1) "
            "then 1 else 0 end) as unknown"
        )
        if self.identifier == 0:
            total, bad, good, unknown = output.aggregate(expr).fetchall()[0]
            self.stats["total"] = int(total)
            self.stats["bad"] = int(bad)
            self.stats["good"] = int(good)
            self.stats["unknown"] = int(unknown)
            labeled = self.stats["bad"] + self.stats["good"]
            self.stats["risk"] = self.stats["bad"] / labeled if labeled else 0.0
            self.stats["match_rate"] = self.stats["lift_benchmark"] = self.stats["call_rate"] = 1.00

        else:
            if output.shape[0] > 0:
                total, bad, good, unknown = output.aggregate(expr).fetchall()[0]
                self.stats["total"] = int(total)
                self.stats["bad"] = int(bad)
                self.stats["good"] = int(good)
                self.stats["unknown"] = int(unknown)
                labeled = self.stats["bad"] + self.stats["good"]
                self.stats["risk"] = self.stats["bad"] / labeled if labeled else 0.0
                self.stats["lift_benchmark"] = self.stats["risk"] / self.tree.get_root_stats("risk")
                self.stats["match_rate"] = self.stats["total"] / self.tree.get_root_total()
                root_bad = self.tree.get_root_bad()
                self.stats["call_rate"] = self.stats["bad"] / root_bad if root_bad else 0.0
            else:
                self.stats["total"] = self.stats["bad"] = self.stats["good"] = 0
                self.stats["unknown"] = 0
                self.stats["risk"] = self.stats["lift_benchmark"] = 0.0
                self.stats["match_rate"] = self.stats["call_rate"] = 0

        self.stats["reliable"] = self.stats["total"] >= self.tree.get_min_sample()
        return 1

    def plot(self):
        """No-op; reserved for future node-level visualization."""
        import warnings

        warnings.warn(
            "Rule.plot() is deprecated and will be removed in a future version.",
            DeprecationWarning,
            stacklevel=2,
        )

    @property
    def exec_kind(self) -> str:
        """Execution semantics: 'subtract' (REJECT/BLOCK) or 'slice' (others)."""
        return "subtract" if coerce_rule_type(self.type).is_intercept else "slice"

    @property
    def exec_label(self) -> str:
        """Chinese badge for exec_kind, shown on the tree chart."""
        return "\u6263\u51cf" if self.exec_kind == "subtract" else "\u5207\u7247"

    @property
    def __tree_node_data__(self):
        """Return pyecharts Tree node data for this rule node."""
        return self.tree_node_data()

    def tree_node_data(self, order=None):
        """Build the pyecharts node dict, optionally numbering execution order.

        Args:
            order: 1-based position in Strategy.execution_plan(); shown as
                ``#k`` so the chart reads in execution (not layout) order.
        """
        if self.status == 1:
            stat = (
                f"({self.stats['total']}, {round(self.stats['risk'] * 100, 2)}%)"
                if self.identifier != 0
                else f"({self.tree.get_root_total()}, "
                f"{round(self.tree.get_root_risk() * 100, 2)}%)"
            )
        else:
            stat = "(null, null)"

        text = self.expr if self.expr else self.sql
        full_text = text if text else ""
        name, width, height = set_text_hard(text, DEFAULT_NODE_WIDTH)
        lift = self.stats.get("risk", 1.0) / self.tree.get_root_risk()
        color = get_color_scale_rgb(lift) if self.status == 1 else DEFAULT_NODE_COLOR
        border_color = get_border_color(self.type)
        if self.identifier == 0:
            badge = "Root"
        elif order is None:
            badge = f"[{self.identifier}\u00b7{self.exec_label}]"
        else:
            badge = f"[{self.identifier} #{order}\u00b7{self.exec_label}]"
        data = {
            "identifier": f"{self.identifier}",
            "name": f"{badge} {name}\n{stat}" if name else f"{badge}\n{stat}",
            "fullText": f"{badge} {full_text} {stat}",
            "symbolSize": [width, height],
            "itemStyle": {"color": color, "borderColor": border_color, "borderWidth": 1},
            "label": {"color": "black", "fontSize": 12},
            "children": [],
        }
        if self.identifier != 0:
            data["lineStyle"] = (
                {"type": "solid"} if self.exec_kind == "subtract" else {"type": "dashed"}
            )
        return data
