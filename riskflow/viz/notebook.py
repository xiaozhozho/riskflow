"""Offline-first Jupyter display for riskflow charts (JupyterLab).

Renders any pyecharts chart into a self-contained HTML document by inlining
the vendored echarts library, so charts paint on intranet machines without
CDN access. Each chart lives in an isolated ``<iframe srcdoc>``: no global
JS state, no notebook-template dependency, and the same bytes can be saved
to a ``.html`` file for review distribution.

Typical use::

    from riskflow.viz.notebook import show, StrategyExplorer
    show(strategy.etree)            # whole tree, height auto
    show(strategy.etree_focus(12))  # one subtree
    StrategyExplorer(strategy).show()  # search + focus + detail panes
"""

from __future__ import annotations

import html
import itertools
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
ECHARTS_FILENAME = "echarts.min.js"
ECHARTS_VERSION = "5.5.1"

_counter = itertools.count(1)
_js_cache: str | None = None


def echarts_js() -> str:
    """Return the vendored echarts source, raising an actionable error."""
    global _js_cache
    if _js_cache is None:
        target = ASSETS_DIR / ECHARTS_FILENAME
        if not target.exists():
            raise FileNotFoundError(
                f"echarts {ECHARTS_VERSION} not vendored at {target}; see viz/assets/SOURCE.txt "
                "for the one-command vendoring step."
            )
        _js_cache = target.read_text(encoding="utf-8")
    return _js_cache


def _dump_option(chart) -> str:
    """Return the chart option as a JS object literal (callbacks stay raw)."""
    inner = getattr(chart, "chart", chart)
    dump = getattr(inner, "dump_options", None)
    if dump is None:
        raise TypeError(f"notebook display needs a chart with dump_options(); got {type(chart)!r}.")
    return dump()


def tree_depth(data: dict) -> int:
    """Depth of nested pyecharts tree data (a lone root is 1)."""
    children = (data or {}).get("children", []) or []
    if not children:
        return 1
    return 1 + max(tree_depth(child) for child in children)


def tree_height(data: dict, base: int = 420, per_depth: int = 80, ceiling: int = 1100) -> int:
    """Cell height for a tree chart so deep trees stop looking squashed."""
    try:
        depth = tree_depth(data)
    except (AttributeError, TypeError, ValueError):
        depth = 3
    return min(base + depth * per_depth, ceiling)


def standalone_html(chart, width: str = "100%", height: int = 700) -> str:
    """Render one chart as a fully offline HTML document (zero external URLs)."""
    cid = f"riskflow_chart_{next(_counter)}"
    width = str(width).strip()
    width_css = width if width.endswith("%") else width + "px"
    lib = echarts_js()
    option = _dump_option(chart)
    script = (
        "var " + cid + " = echarts.init(document.getElementById('" + cid + "'));"
        "var " + cid + "_option = " + option + ";" + cid + ".setOption(" + cid + "_option);"
        "window.addEventListener('resize', function() {" + cid + ".resize();});"
    )
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
        '<body style="margin:0;padding:0">'
        '<div id="'
        + cid
        + '" style="width:'
        + width_css
        + ";height:"
        + str(int(height))
        + 'px;"></div>'
        "<script>" + lib + "</script>"
        "<script>" + script + "</script>"
        "</body></html>"
    )


class NotebookChart:
    """Displays a chart inline in JupyterLab through an isolated iframe."""

    def __init__(self, chart, height: int = 700, width: str = "100%"):
        self.chart = chart
        self.height = int(height)
        self.width = width

    def _repr_html_(self) -> str:
        doc = standalone_html(self.chart, width=self.width, height=self.height)
        return (
            '<iframe srcdoc="' + html.escape(doc, quote=True) + '" '
            'width="100%" height="' + str(self.height + 20) + '" '
            'frameborder="0" loading="lazy"></iframe>'
        )

    def save(self, path) -> Path:
        """Write the standalone document (same bytes as the cell output)."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            standalone_html(self.chart, width=self.width, height=self.height),
            encoding="utf-8",
        )
        return target

    def show(self):
        """Display now; falls back to a saved file outside IPython."""
        try:
            from IPython.display import display
        except ImportError:
            import tempfile

            fallback = Path(tempfile.gettempdir()) / "riskflow-chart.html"
            self.save(fallback)
            print(f"IPython unavailable; chart saved to {fallback}")
            return self
        display(self)
        return self


def show(chart, height=None):
    """Display any EChart/pyecharts chart inline (tree height is automatic)."""
    if height is None:
        data = getattr(chart, "data", None)
        height = tree_height(data) if isinstance(data, dict) else 650
    return NotebookChart(chart, height=height).show()


def find_rules(strategy, keyword: str) -> list:
    """Search rules by id/tag/expression substring (case-insensitive)."""
    needle = str(keyword or "").strip().lower()
    if not needle:
        return []
    hits = []
    for node in strategy._ordered_nodes():
        haystack = " ".join(
            str(part or "") for part in (node.identifier, node.tag, node.expr, node.sql)
        ).lower()
        if needle in haystack:
            stats = node.stats or {}
            hits.append(
                {
                    "id": node.identifier,
                    "tag": node.tag,
                    "type": str(getattr(node.type, "value", node.type)),
                    "expr": node.expr or node.sql,
                    "total": stats.get("total"),
                    "risk": stats.get("risk"),
                }
            )
    return hits


def node_detail(strategy, nid) -> dict:
    """Full detail record for one rule node (raises ValueError when missing)."""
    node = strategy.get_node(nid)
    if node is None:
        raise ValueError(f"Unknown rule node id {nid!r}.")
    from ..core.metrics import wilson_interval as _wilson

    stats = dict(node.stats or {})
    total = int(stats.get("total") or 0)
    bad = int(stats.get("bad") or 0)
    ci_low, ci_high = _wilson(bad, total)
    parent = strategy.parent(nid)
    rank = {row["id"]: row["order"] for row in strategy.execution_plan()}
    return {
        "id": node.identifier,
        "tag": node.tag,
        "type": str(getattr(node.type, "value", node.type)),
        "exec_kind": node.exec_kind,
        "order": rank.get(node.identifier),
        "expr": node.expr or node.sql,
        "parent": parent.identifier if parent is not None else 0,
        "children": [child.identifier for child in strategy.children(nid)],
        "total": total,
        "bad": bad,
        "good": stats.get("good"),
        "risk": stats.get("risk"),
        "lift": stats.get("lift_benchmark"),
        "match_rate": stats.get("match_rate"),
        "call_rate": stats.get("call_rate"),
        "reliable": stats.get("reliable"),
        "ci_low": ci_low,
        "ci_high": ci_high,
    }


def node_detail_html(detail: dict) -> str:
    """Small metrics table for the explorer detail pane."""
    rows = [
        ("节点", "[{}] {}".format(detail.get("id"), detail.get("tag"))),
        ("类型 / 语义", "{} / {}".format(detail.get("type"), detail.get("exec_kind"))),
        ("执行序", "#{}".format(detail.get("order"))),
        ("规则", detail.get("expr")),
        ("样本量", detail.get("total")),
        ("坏账率", ("%.2f%%" % (detail["risk"] * 100)) if detail.get("risk") is not None else None),
        ("lift", ("{:.2f}".format(detail["lift"])) if detail.get("lift") is not None else None),
        ("命中率 / 捕获率", "{} / {}".format(detail.get("match_rate"), detail.get("call_rate"))),
        (
            "Wilson区间",
            "[{:.4f}, {:.4f}]".format(detail.get("ci_low") or 0.0, detail.get("ci_high") or 0.0),
        ),
        ("父节点", detail.get("parent")),
        ("子节点", detail.get("children")),
    ]
    body = "".join(
        f"<tr><td><b>{html.escape(str(key))}</b></td><td>{html.escape(str(value))}</td></tr>"
        for key, value in rows
    )
    return f'<table style="font-size:12px;border-collapse:collapse">{body}</table>'


def _require_widgets():
    """Import ipywidgets plus display, with an actionable error when absent."""
    try:
        import ipywidgets
        from IPython.display import display
    except ImportError as error:
        raise ImportError(
            "StrategyExplorer needs ipywidgets in the risk env: "
            "conda run -n risk pip install ipywidgets"
        ) from error
    return ipywidgets, display


class StrategyExplorer:
    """JupyterLab explorer: search, focus, and inspect 100+ node strategies.

    Left controls drive a re-rendered (folded) tree; the right pane shows the
    selected rule in full. Constructing is cheap; call :meth:`show` to display.
    """

    def __init__(self, strategy, max_children: int = 15, initial_depth: int = 3):
        self.strategy = strategy
        widgets, self._display = _require_widgets()
        self._w = widgets
        self.search = widgets.Text(
            value="",
            placeholder="id / tag / \u8868\u8fbe\u5f0f\u5173\u952e\u5b57",
            description="\u641c\u7d22",
            layout=widgets.Layout(width="45%"),
        )
        self.matches = widgets.Select(
            options=[],
            rows=6,
            description="\u547d\u4e2d",
            layout=widgets.Layout(width="45%"),
        )
        self.depth = widgets.IntSlider(
            value=initial_depth,
            min=1,
            max=8,
            description="\u5c55\u5f00\u5c42\u6570",
            layout=widgets.Layout(width="30%"),
        )
        self.layout = widgets.Dropdown(
            options=["orthogonal", "radial"],
            value="orthogonal",
            description="\u5e03\u5c40",
            layout=widgets.Layout(width="30%"),
        )
        self.width = widgets.IntSlider(
            value=max_children,
            min=5,
            max=40,
            description="\u5bbd\u5c42\u4fdd\u7559",
            layout=widgets.Layout(width="30%"),
        )
        self.locate = widgets.Button(description="\u5b9a\u4f4d\u6e32\u67d3", button_style="primary")
        self.locate.on_click(self._on_locate)
        self.tree_out = widgets.Output(layout=widgets.Layout(width="68%"))
        self.detail_out = widgets.Output(layout=widgets.Layout(width="30%"))
        self.box = widgets.VBox(
            [
                widgets.HBox([self.search, self.locate]),
                self.matches,
                widgets.HBox([self.depth, self.layout, self.width]),
                widgets.HBox([self.tree_out, self.detail_out]),
            ]
        )

    def _render_matches(self):
        hits = find_rules(self.strategy, self.search.value)
        self.matches.options = [
            (
                "{} [{}] {}".format(hit["id"], hit["type"], (hit["tag"] or hit["expr"] or "")),
                hit["id"],
            )
            for hit in hits[:200]
        ]

    def _render_tree(self, focus=None):
        from .charts import ETree

        if focus is None:
            data = self.strategy.tree_data(max_children=self.width.value)
        else:
            data = self.strategy.tree_data(focus=focus, max_children=self.width.value)
        chart = ETree(
            data=data,
            title=self.strategy.name,
            subtitle=self.strategy._etree_subtitle(),
            initial_depth=self.depth.value,
            layout=self.layout.value,
        )
        height = tree_height(data)
        with self.tree_out:
            self.tree_out.clear_output()
            self._display(NotebookChart(chart, height=height))

    def _render_detail(self, nid):
        from IPython.display import HTML

        with self.detail_out:
            self.detail_out.clear_output()
            try:
                self._display(HTML(node_detail_html(node_detail(self.strategy, nid))))
            except ValueError as error:
                self._display(HTML(f"<p>{html.escape(str(error))}</p>"))

    def _on_locate(self, _button):
        self._render_matches()
        focus = self.matches.value if self.matches.options else None
        self._render_tree(focus=focus)
        if focus is not None:
            self._render_detail(focus)

    def show(self):
        """Display the explorer and paint the initial folded overview."""
        self._display(self.box)
        self._render_tree()
        return self
