import codecs
import duckdb
import datetime
import numpy as np
import pandas as pd
from tqdm import tqdm
from io import StringIO
from copy import deepcopy
from treelib import Tree
from typing import Literal
from ..utils import get_logger
from ..viz.charts import ELine, EPage, ETree, ETable, EChart
from ..utils.helpers import round_float
from ..utils.logging import runtime
from .rule import Rule
from .metadata import Metadata
from .result import Result, RuleResult


class Strategy(Tree):
    """Tree-based credit risk strategy executor."""

    (ROOT, DEPTH, WIDTH, ZIGZAG) = list(range(4))
    node_class = Rule

    def __init__(
        self,
        tree=None,
        deep=False,
        node_class=None,
        identifier=None,
        metadata=None,
        log=False,
        name="",
        version="",
        author="",
        **kwargs,
    ):
        """Initialize a strategy tree from metadata and runtime settings."""
        super().__init__(tree, deep, node_class, identifier)
        self.metadata = metadata
        self.log = log
        self.name = name
        self.version = version
        self.author = author
        self.status = 0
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

    def get_metaview(self):
        """Return the DuckDB metaview relation for the full sample."""
        return self.metaview

    def execute_sql(self, sql):
        """Execute a SQL query against the internal DuckDB connection."""
        return self.con.sql(sql)

    def get_metadata_target(self):
        """Return the target column name from metadata."""
        return self.metadata.target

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
        data: Metadata = None,
        expr: str = None,
        sql: str = None,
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
    def run(self):
        """Run every rule node in this strategy tree."""
        for identifier, rule in tqdm(self.nodes.items(), ncols=60, colour='green'):
            status = rule.run()

        self.status = 1
        return self.status

    def stat(self):
        """Compute strategy-level risk metrics after execution."""
        if self.status == 0:
            raise AttributeError('The strategy has not been fully executed.')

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
        return self.result

    def get_nodes_or_stats(
        self,
        type: Literal["block", "reject", "accept", "manual"] = "reject",
        key: str = None,
        func: callable = None,
    ):
        """Return nodes or derived statistics for a rule type."""
        nodes = []
        if type in ('reject', 'block'):
            nodes = [node for node in self.all_nodes() if node.type == type and node.identifier != 0]
        elif type in ('accept', 'manual'):
            nodes = [node for node in self.all_nodes() if node.type == type and node.identifier != 0 and node.is_leaf()]
        else:
            raise ValueError(f'Invalid type: {type}. Must be one of reject, accept, manual, or block.')
        nodes = nodes if key is None else [node.stats[key] for node in nodes]
        stats = func(nodes) if func is not None else nodes
        return stats

    def plot(self):
        if not self.stats:
            raise AttributeError('Strategy not be stated.')

        chartdata = self.stats['chartdata']
        chartdata.iloc[:, 1:] = chartdata.iloc[:, 1:].map(lambda numeric: round(numeric, 4))
        page = EPage()
        eline_cumsum = ELine(data=chartdata.get(['Node', 'Risk', 'Proportion']), title='Risk & Proportion', subtitle='')
        eline_node = ELine(data=chartdata.get(['Node', 'Lift-Last', 'Lift-Benchmark']), title='Lift', subtitle='')
        page.add(eline_cumsum, eline_node)
        return page

    @property
    def etree(self):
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
                        elem.identifier, sort=sort, reverse=reverse
                    )
                )
            if len(__tree_node_data__["children"]) == 0:
                __tree_node_data__ = self.get_node(nid).__tree_node_data__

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
        data = self.__stat_edata__()
        etable = ETable(data=data, title=self.name, subtitle=f"version:{self.version}")
        return etable

    @property
    def epage(self):
        epage = EPage()
        epage.add(self.etable)
        for rtype in self.result.__dict__:
            if rtype in ('reject', 'accept', 'manual'):
                echarts = self.result.__dict__.get(rtype, None).echarts
                for echart in echarts:
                    if isinstance(echart, EChart):
                        epage.add(echart)
        return epage
