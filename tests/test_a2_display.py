"""Scheme 1A+2A: execution badges, overlap guard, capped/focused tree rendering."""

import pytest


def _chain(metadata):
    """Root -> reject(1) -> block(2) -> accept(3) chain."""
    from riskflow.core.strategy import Strategy

    s = Strategy(metadata=metadata, name="display", version="1", author="test")
    s.create_node(tag="r1", identifier=1, parent=0, expr="score < 400", type="reject")
    s.create_node(
        tag="b1",
        identifier=2,
        parent=1,
        expr="score >= 400 and score < 450",
        type="block",
    )
    s.create_node(tag="a1", identifier=3, parent=2, expr="score >= 450", type="accept")
    return s


def test_execution_plan_lists_order_and_kind(metadata):
    """execution_plan must expose numeric order plus subtract/slice kinds."""
    plan = _chain(metadata).execution_plan()
    assert [(row["order"], row["id"]) for row in plan] == [(1, 1), (2, 2), (3, 3)]
    assert [row["exec_kind"] for row in plan] == ["subtract", "subtract", "slice"]
    assert all({"tag", "type", "parent"} <= set(row) for row in plan)


def test_sibling_overlap_warns_but_runs(metadata):
    """Overlapping sibling intercepts warn (not fail) at stat() time."""
    from riskflow.core.strategy import Strategy

    s = Strategy(metadata=metadata, name="overlap", version="1", author="test")
    s.create_node(tag="a", identifier=2, parent=0, expr="score < 500", type="reject")
    s.create_node(tag="b", identifier=10, parent=0, expr="score < 500", type="reject")
    s.run()
    with pytest.warns(UserWarning, match="overlap"):
        s.stat()
    # chain parent/child overlap is impossible: no warning for the chain shape
    import warnings

    clean = _chain(metadata)
    clean.run()
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        clean.stat()
    assert not [w for w in record if "overlap" in str(w.message)]


def test_tree_badges_carry_order_and_kind(metadata):
    """Tree names must show execution order plus subtract/slice badges."""
    s = _chain(metadata)
    s.run()
    s.stat(include_charts=False)
    data = s.tree_data()

    names = []

    def _walk(node):
        names.append(node["name"])
        for child in node.get("children", []):
            _walk(child)

    _walk(data)
    assert any("[1 #1\u00b7\u6263\u51cf]" in name for name in names)
    assert any("[3 #3\u00b7\u5207\u7247]" in name for name in names)
    assert data["name"].startswith("Root")


def test_set_text_hard_caps_box():
    """Very long rules must not produce unbounded node boxes."""
    from riskflow.utils.helpers import set_text_hard

    long_sql = "score < " + " and score < ".join(["400"] * 60)
    name, width, height = set_text_hard(long_sql)
    assert width <= 24 * 8
    assert height <= 7 * 16
    assert name.endswith("\u2026")


def test_pruned_tree_folds_wide_level(metadata):
    """Levels wider than max_children fold into a '+N' aggregate leaf."""
    from riskflow.core.strategy import Strategy

    s = Strategy(metadata=metadata, name="wide", version="1", author="test")
    for ident in range(1, 26):
        s.create_node(
            tag=f"r{ident}",
            identifier=ident,
            parent=0,
            expr=f"score >= {300 + ident} and score < {301 + ident}",
            type="reject",
        )
    s.run()
    s.stat(include_charts=False)
    data = s.tree_data(max_children=20)
    assert len(data["children"]) == 21
    assert "\u5176\u4f595\u6761" in data["children"][-1]["name"]


def test_subtree_focus_roots_at_node(metadata):
    """subtree_data must root the nested data at the requested node."""
    s = _chain(metadata)
    s.run()
    sub = s.subtree_data(2)
    assert sub["identifier"] == "2"
    assert len(sub["children"]) == 1


def test_etree_params(metadata):
    """ETree must accept depth control and an optional edge legend."""
    from riskflow.viz.charts import ETree

    s = _chain(metadata)
    s.run()
    s.stat(include_charts=False)

    def _subtext(chart):
        title = chart.chart.options["title"]
        opts = title.opts if hasattr(title, "opts") else title
        if isinstance(opts, list):
            opts = opts[0]
        return opts.get("subtext", "") if isinstance(opts, dict) else ""

    chart = ETree(data=s.tree_data(), title="t", subtitle="v")
    assert "实线" in _subtext(chart)
    plain = ETree(data=s.tree_data(), title="t", subtitle="v", edge_note=False)
    assert _subtext(plain) == "v"
    focused = s.etree_focus(2, initial_depth=1)
    assert isinstance(focused, ETree)
