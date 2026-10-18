"""Notebook/offline layer: standalone HTML, search, detail, explorer gate."""

import pytest


def test_standalone_html_has_no_remote_urls():
    """Offline proof: the document must not reference any external URL."""
    from riskflow.viz.charts import ETree
    from riskflow.viz.notebook import echarts_js, standalone_html

    assert len(echarts_js()) > 500000  # real library, not a stub
    chart = ETree(data={"name": "r", "children": []}, title="t", subtitle="v")
    doc = standalone_html(chart, height=600)
    assert "assets.pyecharts.org" not in doc
    assert "<script src=" not in doc
    assert '<link rel="stylesheet"' not in doc
    assert "echarts.init" in doc
    assert "setOption" in doc


def test_notebook_chart_repr_and_save(tmp_path):
    """Cell output is an iframe; save() writes the same standalone bytes."""
    from riskflow.viz.charts import ETree
    from riskflow.viz.notebook import NotebookChart

    chart = ETree(data={"name": "r", "children": []}, title="t", subtitle="v")
    obj = NotebookChart(chart, height=600)
    html = obj._repr_html_()
    assert "<iframe" in html and "srcdoc" in html
    target = obj.save(tmp_path / "tree.html")
    assert target.exists()
    assert target.stat().st_size > 500000
    assert "setOption" in target.read_text(encoding="utf-8")


def test_tree_height_scales_with_depth():
    """Cell height grows with tree depth instead of squashing deep trees."""
    from riskflow.viz.notebook import tree_depth, tree_height

    assert tree_depth({"name": "r", "children": []}) == 1
    deep = {"name": "0", "children": [{"name": "1", "children": [{"name": "2", "children": []}]}]}
    assert tree_depth(deep) == 3
    assert tree_height(deep) == 420 + 3 * 80
    assert tree_height(deep, ceiling=500) == 500


def test_find_rules_and_detail(executed_strategy):
    """Search finds rules; detail carries metrics plus lineage."""
    from riskflow.viz.notebook import find_rules, node_detail

    hits = find_rules(executed_strategy, "score")
    assert len(hits) >= 2
    assert all({"id", "tag", "expr", "total"} <= set(hit) for hit in hits)
    assert find_rules(executed_strategy, "   ") == []
    detail = node_detail(executed_strategy, hits[0]["id"])
    assert detail["total"] > 0
    assert detail["ci_low"] <= detail["ci_high"]
    assert "children" in detail and "order" in detail
    with pytest.raises(ValueError, match="Unknown rule"):
        node_detail(executed_strategy, 99999)


def test_explorer_import_gate():
    """Missing ipywidgets must fail with an install hint, never a bare crash."""
    from riskflow.viz import notebook

    try:
        notebook._require_widgets()
    except ImportError as error:
        assert "ipywidgets" in str(error)


def test_explorer_constructs_without_display(executed_strategy):
    """Explorer init stays cheap and display-free (render happens on show)."""
    pytest.importorskip("ipywidgets")
    from riskflow.viz.notebook import StrategyExplorer

    explorer = StrategyExplorer(executed_strategy)
    assert explorer.search.value == ""
    assert explorer.depth.value == 3
    assert explorer.width.value == 15


def test_etree_beauty_dump():
    """Beauty options must reach the echarts option (radial/leaves/tools)."""
    from riskflow.viz.charts import ETree

    dump = ETree(
        data={"name": "r", "children": []}, title="t", subtitle="v", layout="radial"
    ).chart.dump_options()
    assert '"layout": "radial"' in dump
    assert '"position": "right"' in dump  # leaves outside
    assert '"position": "inside"' in dump  # inner nodes
    assert "saveAsImage" in dump
    assert "adjacency" in dump


def test_etree_subtitle_carries_rates(executed_strategy):
    """Review screenshots carry headline rates in the subtitle."""
    subtitle = executed_strategy._etree_subtitle()
    assert "通过率" in subtitle
    assert "剩余坏账" in subtitle
