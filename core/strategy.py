import codecs
import datetime
import hashlib
import json
import warnings
from collections.abc import Callable
from copy import deepcopy
from io import StringIO
from pathlib import Path
from typing import Any, Literal

import duckdb
import numpy as np
import pandas as pd
from tqdm import tqdm
from treelib.tree import Tree

from ..config import MIN_SAMPLE
from ..enums import RuleType, coerce_rule_type
from ..utils import get_logger
from ..utils.helpers import round_float
from ..utils.logging import runtime
from .metadata import Metadata
from .result import PortfolioSummary, Result, RuleResult
from .rule import Rule
from .schema import EXTRA_NODE_FIELDS, validate_spec, yaml_module


class Strategy(Tree):
    """Tree-based credit risk strategy executor."""

    (ROOT, DEPTH, WIDTH, ZIGZAG) = list(range(4))
    node_class = Rule
    root: Rule  # narrowed from treelib's str | None

    def __init__(
        self,
        tree=None,
        deep=False,
        node_class=None,
        identifier=None,
        metadata: Metadata | None = None,
        log=False,
        name="",
        version="",
        author="",
        **kwargs,
    ):
        """Initialize a strategy tree from metadata and runtime settings."""
        super().__init__(tree, deep, node_class, identifier)
        if metadata is None:
            raise ValueError("Strategy requires a Metadata instance.")
        self.metadata: Metadata = metadata
        self.log = log
        self.name = name
        self.version = version
        self.author = author
        self.status = 0
        self.min_sample = MIN_SAMPLE  # overridable via kwargs
        self.create_time = datetime.datetime.now()
        self.logger = get_logger(__name__)
        self.result = Result(self)
        self.__dict__.update(kwargs)
        self.con = duckdb.connect()
        self.con.register("metaview", self.metadata.data)
        self.metaview = self.con.sql("select * from metaview;")
        self.root = self.create_node(tag="Root", identifier=0, data=None, type="accept")

    # ---- facade methods: encapsulate internal DuckDB / metadata details ----

    def get_root_stats(self, key):
        """Return a root node statistic by key."""
        return self.root.stats.get(key)

    def get_root_total(self):
        """Return root sample total count."""
        return self.root.stats["total"]

    def get_root_bad(self):
        """Return root sample bad count."""
        return self.root.stats["bad"]

    def get_root_risk(self):
        """Return root sample risk rate."""
        return self.root.stats.get("risk", 1.0)

    def get_min_sample(self) -> int:
        """Return the minimum node sample size treated as statistically reliable."""
        return self.min_sample

    def get_metaview(self):
        """Return the DuckDB metaview relation for the full sample."""
        return self.metaview

    def execute_sql(self, sql):
        """Execute a SQL query against the internal DuckDB connection."""
        return self.con.sql(sql)

    def get_metadata_target(self):
        """Return the target column name from metadata."""
        return self.metadata.target

    def refresh_view(self) -> "Strategy":
        """Re-register the sample frame so new/merged data is visible to rules."""
        try:
            self.con.unregister("metaview")
        except Exception:
            pass
        self.con.register("metaview", self.metadata.data)
        self.metaview = self.con.sql("select * from metaview;")
        return self

    def validate_topology(self) -> "Strategy":
        """Warn about terminal (accept/manual/block) nodes that still have children.

        Children of a terminal node still execute (chain semantics), but type-level
        aggregation only counts leaf accept/manual nodes, so a non-leaf terminal
        is usually a modeling mistake worth surfacing without breaking runs.
        """
        offenders = [
            node.identifier
            for node in self.all_nodes()
            if node.identifier != 0
            and coerce_rule_type(node.type).is_terminal
            and len(self.children(node.identifier)) > 0
        ]
        if offenders:
            warnings.warn(
                f"Terminal nodes should be leaves, got children under node(s) {offenders}. "
                "Type-level aggregation only counts leaf accept/manual nodes.",
                UserWarning,
                stacklevel=3,
            )
        return self

    def portfolio_summary(self) -> PortfolioSummary:
        """Return the decisions-based portfolio summary (requires run + stat data)."""
        from .groups import portfolio_groups_from_decisions
        from .metrics import aggregate_portfolio

        if self.status == 0:
            raise AttributeError("The strategy has not been fully executed.")
        metadata = self.metadata
        keys = [metadata.by] if isinstance(metadata.by, str) else list(metadata.by)
        groups = portfolio_groups_from_decisions(
            self.decisions(), metadata.data, keys, metadata.target, metadata.bad
        )
        root = self.root.stats
        return PortfolioSummary(
            **aggregate_portfolio(root["total"], root["bad"], groups)
        )

    def diff(self, other: "Strategy") -> dict:
        """Compare rule sets with another strategy by node id."""
        fields = ("tag", "type", "expr", "sql", "parent")

        def _index(strategy: "Strategy") -> dict:
            index = {}
            for node in strategy.all_nodes():
                if node.identifier == 0:
                    continue
                parent = strategy.parent(node.identifier)
                index[node.identifier] = {
                    "tag": node.tag,
                    "type": (
                        node.type.value if isinstance(node.type, RuleType) else node.type
                    ),
                    "expr": node.expr,
                    "sql": node.sql,
                    "parent": parent.identifier if parent is not None else 0,
                }
            return index

        left, right = _index(self), _index(other)
        changed = []
        for ident in sorted(set(left) & set(right)):
            differ = [key for key in fields if left[ident][key] != right[ident][key]]
            if differ:
                changed.append(
                    {"id": ident, "fields": differ, "left": left[ident], "right": right[ident]}
                )
        return {
            "added": sorted(set(right) - set(left)),
            "removed": sorted(set(left) - set(right)),
            "changed": changed,
        }

    def copy(self):
        """Return a deep copy of this strategy."""
        return deepcopy(self)

    @property
    def nids(self):
        return [node.identifier for node in self.all_nodes_itr() if isinstance(node.identifier, int)]

    def create_node(
        self,
        tag=None,
        identifier=None,
        parent=None,
        data: Metadata | None = None,
        expr: str | None = None,
        sql: str | None = None,
        type: Literal["block", "reject", "accept", "manual"] = "reject",
        **kwargs,
    ):
        """Create and attach a rule node."""
        node = self.node_class(
            tag=tag,
            identifier=identifier,
            data=data,
            tree=self,
            expr=expr,
            sql=sql,
            type=type,
            **kwargs,
        )
        self.add_node(node, parent)
        return node

    @runtime
    def run(self, progress: bool = False):
        """Run every rule node in this strategy tree."""
        self.refresh_view()
        for _, rule in tqdm(self.nodes.items(), ncols=60, colour="green", disable=not progress):
            rule.run()

        self.status = 1
        return self.status

    def stat(self):
        """Compute strategy-level risk metrics after execution."""
        if self.status == 0:
            raise AttributeError('The strategy has not been fully executed.')

        self.validate_topology()

        self.result.param = RuleResult(self, type='param')
        self.result.param.init()
        self.result.root = RuleResult(self, type='root')
        self.result.root.init()
        self.result.reject = RuleResult(self, type='reject')
        self.result.reject.init()
        self.result.accept = RuleResult(self, type='accept')
        self.result.accept.init()
        self.result.manual = RuleResult(self, type='manual')
        self.result.manual.init()
        self.result.block = RuleResult(self, type='block')
        self.result.block.init()
        self.result.portfolio = RuleResult(self, type='portfolio')
        self.result.portfolio.init()
        return self.result

    def get_nodes_or_stats(
        self,
        type: Literal["block", "reject", "accept", "manual"] | RuleType = "reject",
        key: str | None = None,
        func: Callable[..., Any] | None = None,
    ):
        """Return nodes or derived statistics for a rule type."""
        wanted = coerce_rule_type(type)
        nodes = []
        if wanted in (RuleType.REJECT, RuleType.BLOCK):
            nodes = [node for node in self.all_nodes() if coerce_rule_type(node.type) == wanted and node.identifier != 0]
        elif wanted in (RuleType.ACCEPT, RuleType.MANUAL):
            nodes = [node for node in self.all_nodes() if coerce_rule_type(node.type) == wanted and node.identifier != 0 and node.is_leaf()]
        else:
            raise ValueError(f'Invalid type: {type}. Must be one of reject, accept, manual, or block.')
        nodes = nodes if key is None else [node.stats[key] for node in nodes]
        stats = func(nodes) if func is not None else nodes
        return stats

    def plot(self):
        """Render the strategy report page (alias of the ``epage`` property)."""
        return self.epage

    @property
    def etree(self):
        from ..viz.charts import ETree

        data = self.__to_tree_data__()
        etree = ETree(data=data, title=self.name, subtitle=self.version)
        return etree

    @property
    def txt(self):
        return self.__str__()

    def to_graphviz(
            self,
            filename=None,
            shape="sllipse",
            graph="digraph",
            filter=None,
            key=None,
            reverse=False,
            sorting=True,
    ):
        """Exports the tree in the dot format of the graphviz software"""
        nodes, connections = [], []
        if self.nodes:
            for n in self.expand_tree(
                    mode=self.WIDTH,
                    filter=filter,
                    key=key,
                    reverse=reverse,
                    sorting=sorting,
            ):
                nid = self[n].identifier
                state = '"{0}" [label="{1}\n{2} :-> {3}", shape={4}]'.format(nid, self[n].identifier, self[n].tag, self[n].type, shape)
                nodes.append(state)

                for c in self.children(nid):
                    cid = c.identifier
                    edge = "->" if graph == "digraph" else "--"
                    connections.append(('"{0}" ' + edge + ' "{1}"').format(nid, cid))

        is_plain_file = filename is not None
        if is_plain_file:
            f = codecs.open(filename, "w", "utf-8")
        else:
            f = StringIO()

        f.write(graph + " tree {\n")
        for n in nodes:
            f.write("\t" + n + "\n")

        if len(connections) > 0:
            f.write("\n")

        for c in connections:
            f.write("\t" + c + "\n")

        f.write("}")
        if not is_plain_file:
            print(f.getvalue())
        f.close()

    def __log__(self, msg):
        record = self.logger.info if self.log else print
        return record(msg)

    def __to_tree_data__(self, nid=None, key=None, sort=True, reverse=False, with_data=False):
        """Transform the whole tree into a pyecharts.Tree.data format"""
        nid = 0 if not nid else nid
        __tree_node_data__ = self.get_node(nid).__tree_node_data__

        if with_data:
            __tree_node_data__["data"] = self[nid].data

        if self[nid].expanded:
            queue = [self[i] for i in self[nid].successors(self._identifier)]
            key = (lambda x: x) if (key is None) else key
            if sort:
                queue.sort(key=key, reverse=reverse)

            for elem in queue:
                __tree_node_data__["children"].append(
                    self.__to_tree_data__(
                        elem.identifier,
                        sort=sort,
                        reverse=reverse,
                        with_data=with_data,
                    )
                )

        return __tree_node_data__

    def __str__(self):
        self._reader = ""

        def write(line):
            self._reader += line.decode("utf-8") + "\n"

        self.__print_backend(func=write)
        return self._reader

    def __print_backend(
            self,
            nid=None,
            level=ROOT,
            idhidden=True,
            filter=None,
            key=None,
            reverse=False,
            line_type="ascii-ex",
            data_property=None,
            sorting=True,
            func=print,
    ):
        if data_property:
            if idhidden:
                def get_label(node):
                    return getattr(node.data, data_property)
            else:
                def get_label(node):
                    return "%s:%s" % (node.identifier, getattr(node.data, data_property))
        else:
            if idhidden:
                def get_label(node):
                    return "%s :-> %s" % (node.tag, node.type)
            else:
                def get_label(node):
                    return "%s[%s] :-> %s" % (node.tag, node.identifier, node.type)

        if sorting and key is None:
            def key(node):
                return node

        for pre, node in self.__get(nid, level, filter, key, reverse, line_type, sorting):
            label = get_label(node)
            func("{0}{1}".format(pre, label).encode("utf-8"))

    def __get(self, nid, level, filter_, key, reverse, line_type, sorting):
        if filter_ is None:
            def filter_(node):
                return True

        dt = {
            "ascii": ("|", "|-- ", "+-- "),
            "ascii-ex": ("\u2502", "\u251c\u2500\u2500 ", "\u2514\u2500\u2500 "),
            "ascii-exr": ("\u2502", "\u251c\u2500\u2500 ", "\u2570\u2500\u2500 "),
            "ascii-em": ("\u2551", "\u2560\u2550\u2550 ", "\u255a\u2550\u2550 "),
            "ascii-emv": ("\u2551", "\u255f\u2500\u2500 ", "\u2559\u2500\u2500 "),
            "ascii-emh": ("\u2502", "\u255e\u2550\u2550 ", "\u2558\u2550\u2550 "),
        }[line_type]

        return self.__get_iter(nid, level, filter_, key, reverse, dt, [], sorting)

    def __get_iter(self, nid, level, filter_, key, reverse, dt, is_last, sorting):
        dt_vertical_line, dt_line_box, dt_line_corner = dt
        nid = self.root if nid is None else nid
        node = self[nid.identifier if isinstance(nid, Rule) else nid]

        if level == self.ROOT:
            yield "", node
        else:
            leading = "".join(
                map(lambda x: dt_vertical_line + " " * 3 if not x else " " * 4, is_last[0:-1])
            )
            lasting = dt_line_corner if is_last[-1] else dt_line_box
            yield leading + lasting, node

        if filter_(node) and node.expanded:
            children = [self[i] for i in node.successors(self._identifier) if filter_(self[i])]
            idxlast = len(children) - 1
            if sorting:
                if key:
                    children.sort(key=key, reverse=reverse)
                elif reverse:
                    children = reversed(children)
            level += 1
            for idx, child in enumerate(children):
                is_last.append(idx == idxlast)
                for item in self.__get_iter(child.identifier, level, filter_, key, reverse, dt, is_last, sorting):
                    yield item
                is_last.pop()

    def __stat_edata__(self):
        edata1 = pd.DataFrame.from_dict(self.result.param.data, orient='index') \
            .reset_index().head(5) \
            .rename(columns={'index': 'StrategyIndicator', 0: 'StrategIndicatorValue'})
        edata1['StrategyIndicator'] = ['Name', 'Version', 'Author', 'RunTime', 'Createtime']

        edata2 = pd.DataFrame.from_dict(self.result.root.data, orient='index') \
            .reset_index() \
            .rename(columns={'index': 'SampleIndicator', 0: 'SampleIndicatorValue'})
        edata2['SampleIndicator'] = ['Total', 'Bad', 'Good', 'Missing', 'Benchmark']
        edata = pd.concat([edata1, edata2], axis=1)
        return edata

    @property
    def etable(self):
        from ..viz.charts import ETable

        data = self.__stat_edata__()
        etable = ETable(data=data, title=self.name, subtitle=f"version:{self.version}")
        return etable

    @property
    def epage(self):
        from ..viz.charts import EChart, EPage

        epage = EPage()
        epage.add(self.etable)
        for rtype in ("reject", "accept", "manual", "block"):
            echarts = getattr(self.result, rtype).echarts
            for echart in echarts:
                if isinstance(echart, EChart):
                    epage.add(echart)
        return epage

    # ---- declarative specification ----

    def to_dict(self) -> dict:
        """Serialize this strategy tree into a declarative specification."""
        nodes = []
        for node in sorted(self.all_nodes(), key=lambda item: str(item.identifier)):
            if node.identifier == 0:
                continue
            if not isinstance(node.identifier, int):
                raise ValueError(
                    "to_dict requires integer node identifiers; node "
                    f"{node.tag!r} has {node.identifier!r}. "
                    "Create nodes with an explicit identifier=..."
                )
            parent = self.parent(node.identifier)
            spec = {
                "id": node.identifier,
                "parent": parent.identifier if parent is not None else 0,
                "tag": node.tag,
                "type": node.type.value if isinstance(node.type, RuleType) else node.type,
            }
            if node.expr:
                spec["expr"] = node.expr
            if node.sql:
                spec["sql"] = node.sql
            for extra in EXTRA_NODE_FIELDS:
                if extra in node.__dict__:
                    spec[extra] = node.__dict__[extra]
            nodes.append(spec)

        return {
            "name": self.name,
            "version": self.version,
            "author": self.author,
            "min_sample": self.min_sample,
            "nodes": nodes,
        }

    @classmethod
    def from_dict(
        cls, spec: dict, metadata: Metadata, strict: bool = True, **kwargs
    ) -> "Strategy":
        """Build a strategy from a declarative specification.

        Nodes are created parent-first, so the specification may list them in any
        order. With ``strict=True`` (the default) every expression is dry-run
        against the sample on a sandboxed connection before returning.
        """
        normalized = validate_spec(spec)
        strategy = cls(
            metadata=metadata,
            name=normalized.get("name", ""),
            version=normalized.get("version", ""),
            author=normalized.get("author", ""),
            min_sample=normalized.get("min_sample", MIN_SAMPLE),
            **kwargs,
        )

        pending = {node["id"]: node for node in normalized["nodes"]}
        created = {0}
        while pending:
            ready = []
            for ident in sorted(pending):
                node = pending[ident]
                if node["parent"] in created:
                    ready.append(node)
            if not ready:
                raise ValueError("Cannot resolve node creation order; check the parent chain.")
            for node in ready:
                extra = {
                    field: value
                    for field, value in node.items()
                    if field not in ("id", "parent", "tag", "type", "expr", "sql")
                }
                strategy.create_node(
                    tag=node.get("tag"),
                    identifier=node["id"],
                    parent=node["parent"],
                    expr=node.get("expr"),
                    sql=node.get("sql"),
                    type=node["type"],
                    **extra,
                )
                created.add(node["id"])
                del pending[node["id"]]

        if strict:
            strategy.validate_exprs()
        return strategy

    def to_json(self, indent: int = 2) -> str:
        """Return the declarative specification as JSON text."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False, default=str)

    @classmethod
    def from_json(cls, text: str, metadata: Metadata, strict: bool = True, **kwargs) -> "Strategy":
        """Build a strategy from JSON text."""
        return cls.from_dict(json.loads(text), metadata, strict=strict, **kwargs)

    def to_yaml(self) -> str:
        """Return the declarative specification as YAML text."""
        return yaml_module().safe_dump(self.to_dict(), allow_unicode=True, sort_keys=False)

    @classmethod
    def from_yaml(cls, text: str, metadata: Metadata, strict: bool = True, **kwargs) -> "Strategy":
        """Build a strategy from YAML text."""
        return cls.from_dict(yaml_module().safe_load(text), metadata, strict=strict, **kwargs)

    def to_file(self, path: str | Path) -> Path:
        """Write the specification to a .json/.yaml/.yml file chosen by suffix."""
        target = Path(path)
        suffix = target.suffix.lower()
        if suffix == ".json":
            text = self.to_json()
        elif suffix in (".yaml", ".yml"):
            text = self.to_yaml()
        else:
            raise ValueError(
                f"Unsupported specification suffix {suffix!r}; use .json/.yaml/.yml."
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    @classmethod
    def from_file(
        cls, path: str | Path, metadata: Metadata, strict: bool = True, **kwargs
    ) -> "Strategy":
        """Build a strategy from a .json/.yaml/.yml specification file."""
        source = Path(path)
        text = source.read_text(encoding="utf-8")
        suffix = source.suffix.lower()
        if suffix == ".json":
            return cls.from_json(text, metadata, strict=strict, **kwargs)
        if suffix in (".yaml", ".yml"):
            return cls.from_yaml(text, metadata, strict=strict, **kwargs)
        raise ValueError(f"Unsupported specification suffix {suffix!r}; use .json/.yaml/.yml.")

    def validate_exprs(self) -> "Strategy":
        """Dry-run every rule expression against the sample on a sandboxed connection.

        The sandbox disables DuckDB ``enable_external_access``, so an expression that
        slipped past :func:`core.schema.validate_expr` still cannot reach the
        filesystem or the network. Raises ValueError listing every invalid node.
        """
        sandbox = duckdb.connect(config={"enable_external_access": "false"})
        try:
            sandbox.register("metaview", self.metadata.data)
            errors = []
            for node in sorted(self.all_nodes(), key=lambda item: str(item.identifier)):
                if node.identifier == 0 or not node.expr:
                    continue
                try:
                    sandbox.sql(f"select 1 from metaview where ({node.expr}) limit 0").fetchall()
                except Exception as error:
                    errors.append(f"node {node.identifier}: {error}")
            if errors:
                raise ValueError("Invalid rule expression(s): " + " | ".join(errors))
        finally:
            sandbox.close()
        return self

    def fingerprint(self, detail: bool = False):
        """Return a stable digest of the sample summary and the rule definition.

        The digest changes when the rule set, the strategy settings, or the sample
        shape/columns/target distribution change, so it can key cached results and
        regression baselines. With ``detail=True`` the hashed payload is returned too.
        """
        data = self.metadata.data
        target = self.metadata.target
        nodes = []
        for node in sorted(self.all_nodes(), key=lambda item: str(item.identifier)):
            if node.identifier == 0:
                continue
            parent = self.parent(node.identifier)
            nodes.append(
                {
                    "id": str(node.identifier),
                    "parent": str(parent.identifier) if parent is not None else "0",
                    "type": node.type,
                    "tag": node.tag,
                    "expr": node.expr,
                    "sql": node.sql,
                }
            )

        payload = {
            "name": self.name,
            "version": self.version,
            "min_sample": self.min_sample,
            "metadata": {
                "on": self.metadata.on,
                "by": self.metadata.by,
                "target": target,
                "bad": self.metadata.bad,
                "nan": self.metadata.nan,
                "rows": len(data),
                "columns": [str(column) for column in data.columns],
                "dtypes": [str(dtype) for dtype in data.dtypes],
                "bad_count": (
                    len(data[data[target] == self.metadata.bad]) if target in data else None
                ),
                "on_min": str(data[self.metadata.on].min()),
                "on_max": str(data[self.metadata.on].max()),
            },
            "nodes": nodes,
        }
        encoded = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        if detail:
            return {"digest": digest, **payload}
        return digest

    def decisions(self) -> pd.DataFrame:
        """Assign every sample row to the rule that decides it.

        Rows rejected by a rule are attributed to the first rejecting rule; rows
        matched by a terminal (accept/manual/block) node are attributed to that node;
        every remaining row keeps the root label, i.e. the accepted portfolio. Reject
        slices are disjoint by construction, so the assignment is unique.
        """
        if self.status == 0:
            raise AttributeError("The strategy has not been fully executed.")

        keys = [self.metadata.by] if isinstance(self.metadata.by, str) else list(self.metadata.by)
        frame = self.metaview.df()[keys].copy()
        frame["rule_id"] = f"{self.root.identifier}"
        frame["rule_tag"] = self.root.tag
        frame["rule_type"] = self.root.type.value if isinstance(self.root.type, RuleType) else self.root.type
        if frame.empty:
            return frame

        if frame.duplicated(subset=keys).any():
            warnings.warn(
                "decisions() join keys are not unique; duplicates share attribution.",
                UserWarning,
                stacklevel=2,
            )
        frame["_key"] = list(map(tuple, frame[keys].to_numpy()))
        assigned = pd.Series(False, index=frame.index)

        ordered = sorted(
            (node for node in self.all_nodes() if node.identifier != 0),
            key=lambda item: str(item.identifier),
        )
        rejects = [node for node in ordered if coerce_rule_type(node.type) == RuleType.REJECT]
        terminals = [node for node in ordered if coerce_rule_type(node.type) != RuleType.REJECT]

        for node in rejects + terminals:
            relation = getattr(node, "reject", None) if coerce_rule_type(node.type) == RuleType.REJECT else node.output
            if relation is None:
                continue
            slice_keys = relation.df()[keys]
            if slice_keys.empty:
                continue
            key_set = set(map(tuple, slice_keys.to_numpy()))
            mask = frame["_key"].isin(key_set) & ~assigned
            if not mask.any():
                continue
            frame.loc[mask, "rule_id"] = f"{node.identifier}"
            frame.loc[mask, "rule_tag"] = node.tag
            frame.loc[mask, "rule_type"] = node.type.value if isinstance(node.type, RuleType) else node.type
            assigned = assigned | mask

        return frame.drop(columns=["_key"])
