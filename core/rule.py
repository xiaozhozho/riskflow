import dtreeviz
import pandas as pd
from sklearn.tree import DecisionTreeClassifier
from tqdm import tqdm
from treelib import Node
from typing import Literal

from ..config import DEFAULT_NODE_COLOR, DEFAULT_NODE_WIDTH
from ..utils.helpers import get_border_color, get_color_scale_rgb, set_text_hard
from ..viz.charts import ELine


class Threshold:
    """Threshold scanner for evaluating feature cutoffs on a rule node."""

    def __init__(self, bins=30, sign=1):
        self.bins = bins
        self.sign = sign
        self.x = ""
        self.y = ""
        self.data = None

    def plot(self):
        """Render the fitted threshold chart in a notebook."""
        self.chart.init().show()

    def stat(self, threshold, sign: int = 1):
        """Calculate risk and sample share at one threshold."""
        if sign > 0:
            expr = f"`{self.x}`>={threshold}"
        elif sign < 0:
            expr = f"`{self.x}`<={threshold}"
        else:
            raise ValueError("The param sign not be equal to zero!")

        stats = self.data.query(expr)[self.y].agg(["mean", "count"])
        return sign, threshold, stats["mean"], stats["count"] / len(self.data)

    @property
    def thresholds(self):
        """Return candidate thresholds for the configured feature."""
        uniques = self.data[self.x].unique()
        start, end = self.data[self.x].min(), self.data[self.x].max()
        if len(uniques) >= self.bins:
            thresholds = range(start + self.bins, end, (end - start) // self.bins)
        else:
            thresholds = sorted(uniques)[1:-1]
        return thresholds

    def fit(self, x: str, y: str, sign: int = None):
        """Fit threshold statistics for one feature and target."""
        sign = sign if sign is not None else self.sign
        self.x, self.y = x, y
        self.data = self.node.input.df().get([x, y])

        chart_data = {"Threshold": [], "Risk": [], "Percent": []}
        for threshold in tqdm(self.thresholds, ncols=60, colour="green"):
            stats = self.stat(threshold, sign=sign)
            chart_data["Threshold"].append(stats[1])
            chart_data["Risk"].append(stats[2])
            chart_data["Percent"].append(stats[3])

        self.chart = ELine(pd.DataFrame(chart_data), title=f"{self.x}", subtitle="")
        return self


class Rule(Node):
    """Executable risk strategy rule node."""

    def __init__(
        self,
        tag=None,
        identifier=None,
        expanded=True,
        data=None,
        tree=None,
        expr: str = None,
        sql: str = None,
        type: Literal["block", "reject", "accept", "manual"] = "reject",
        **kwargs,
    ):
        super().__init__(tag, identifier, expanded, data)
        self.tag = tag if tag else (expr if expr else sql)
        self.tree = tree
        self.expr = expr
        self.sql = sql
        self.type = type
        self.input = None
        self.output = None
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
        expr: str = None,
        sql: str = None,
        type: Literal["block", "reject", "accept", "manual"] = "reject",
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
        nxt = node if node.type == "reject" else self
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
        feature: list = None,
        target: str = None,
        class_name: list = None,
        model=None,
        **kwargs,
    ):
        """Discover candidate split rules with a decision tree."""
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

    def filter(self, expr: str = None):
        """Apply a DuckDB filter expression to the node input."""
        expr = expr if expr is not None else self.expr
        return self.input.filter(expr)

    def execute(self, sql: str = None):
        """Execute a SQL rule against the node input view."""
        sql = (sql if sql is not None else self.sql).replace("view", str(self.identifier))
        self.input.create(f"{self.identifier}")
        return self.tree.execute_sql(sql)

    def run(self):
        """Run this rule node and collect its statistics."""
        if self.identifier == 0:
            self.input = self.output = self.tree.get_metaview()
            self.status = 1
        else:
            if self.previous.status == 1:
                self.input = self.previous.output
                if self.type != "reject":
                    self.output = self.__run__(self.expr, self.sql)
                else:
                    self.reject = self.__run__(self.expr, self.sql)
                    self.output = self.input.except_(self.reject)
                self.status = 1
            else:
                self.previous.run()
                self.run()

        self.status = self.__stat__()
        return self.status

    def __run__(self, expr: str = None, sql: str = None):
        if expr is not None:
            return self.filter(expr)
        elif sql is not None:
            return self.execute(sql)
        else:
            raise ValueError("Parameters expr and sql require at least one!")

    def __stat__(self):
        if self.status == 0:
            raise AttributeError(f"RuleNode(identifier={self.identifier}) not activated.")

        output = self.reject if self.type == "reject" else self.output
        expr = (
            f"count(1) as total, sum({self.tree.get_metadata_target()}) as bad, "
            "total-bad as good, bad / total as risk"
        )
        if self.identifier == 0:
            self.stats["total"], self.stats["bad"], self.stats["good"], self.stats["risk"] = (
                output.aggregate(expr).fetchall()[0]
            )
            self.stats["match_rate"] = self.stats["lift_benchmark"] = self.stats["call_rate"] = 1.00

        else:
            if output.shape[0] > 0:
                self.stats["total"], self.stats["bad"], self.stats["good"], self.stats["risk"] = (
                    output.aggregate(expr).fetchall()[0]
                )
                self.stats["lift_benchmark"] = self.stats["risk"] / self.tree.get_root_stats("risk")
                self.stats["match_rate"] = self.stats["total"] / self.tree.get_root_total()
                self.stats["call_rate"] = self.stats["bad"] / self.tree.get_root_bad()
            else:
                self.stats["total"] = self.stats["bad"] = self.stats["good"] = 0
                self.stats["match_rate"] = self.stats["call_rate"] = 0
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
    def __tree_node_data__(self):
        """Return pyecharts Tree node data for this rule node."""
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
        name, width, height = set_text_hard(text, DEFAULT_NODE_WIDTH)
        lift = self.stats.get("risk", 1.0) / self.tree.get_root_risk()
        color = get_color_scale_rgb(lift) if self.status == 1 else DEFAULT_NODE_COLOR
        border_color = get_border_color(self.type)
        data = {
            "identifier": f"{self.identifier}",
            "name": f"[{self.identifier}] {name}\n{stat}" if name else f"Root\n{stat}",
            "symbolSize": [width, height],
            "itemStyle": {"color": color, "borderColor": border_color, "borderWidth": 1},
            "label": {"color": "black", "fontSize": 12},
            "children": [],
        }
        return data
