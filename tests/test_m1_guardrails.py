"""Verify M1 guardrails: sample-size reliability, empty nodes, threshold selection."""

import pandas as pd
import pytest


def _tiny_metadata():
    """Build a deterministic 10-row metadata frame (below MIN_SAMPLE)."""
    from riskflow.core.metadata import Metadata

    data = pd.DataFrame(
        {
            "apply_date": pd.date_range("2024-01-01", periods=10, freq="D"),
            "user_id": [f"U{i:04d}" for i in range(10)],
            "score": list(range(300, 310)),
            "target": [0, 0, 0, 1, 0, 0, 0, 0, 1, 0],
        }
    )
    return Metadata(data=data, on="apply_date", by="user_id", target="target", bad=1, nan=99999999)


def _run_single_reject(metadata, expr, **kwargs):
    """Build and execute a one-rule strategy, returning it."""
    from riskflow.core.strategy import Strategy

    strategy = Strategy(metadata=metadata, name="probe", version="0.1.0", author="test", **kwargs)
    strategy.create_node(tag=expr, parent=0, expr=expr, type="reject")
    strategy.run()
    strategy.stat()
    return strategy


def _only_rule_node(strategy):
    """Return the single non-root node of a one-rule strategy."""
    nodes = [node for node in strategy.all_nodes() if node.identifier != 0]
    assert len(nodes) == 1, f"expected exactly one rule node, got {len(nodes)}"
    return nodes[0]


def _reject_nodes(strategy, non_empty=False):
    """Return the reject nodes of a strategy, optionally only non-empty ones."""
    nodes = strategy.get_nodes_or_stats(type="reject")
    if non_empty:
        nodes = [node for node in nodes if node.stats["total"] > 0]
    assert nodes, "strategy must contain a matching reject node"
    return nodes


def test_empty_reject_node_exposes_risk_keys(metadata):
    """An empty reject slice must not break report generation (regression)."""
    strategy = _run_single_reject(metadata, "score < 0")

    stats = _only_rule_node(strategy).stats
    assert stats["total"] == 0
    assert stats["risk"] == 0.0
    assert stats["lift_benchmark"] == 0.0
    assert stats["match_rate"] == 0
    assert stats["call_rate"] == 0

    # used to raise KeyError: 'risk' while building the report
    edata = strategy.result.reject.edata
    assert list(edata["node_reliable"]) == [False]


def test_reliable_flag_follows_min_sample():
    """reliable must reflect the strategy-level min_sample threshold."""
    strategy = _run_single_reject(_tiny_metadata(), "score >= 0")
    assert strategy.get_min_sample() == 30
    assert _only_rule_node(strategy).stats["total"] == 10
    assert _only_rule_node(strategy).stats["reliable"] is False
    assert strategy.root.stats["reliable"] is False

    relaxed = _run_single_reject(_tiny_metadata(), "score >= 0", min_sample=5)
    assert relaxed.get_min_sample() == 5
    assert relaxed.root.stats["reliable"] is True


def test_reliable_flag_agrees_with_min_sample(executed_strategy):
    """reliable is exactly the min_sample comparison on the node sample size."""
    min_sample = executed_strategy.get_min_sample()
    assert executed_strategy.root.stats["reliable"] is True
    for node in executed_strategy.all_nodes():
        if node.identifier == 0:
            continue
        assert node.stats["reliable"] == (node.stats["total"] >= min_sample)


def test_existing_metric_definitions_unchanged(executed_strategy):
    """M1 must not change existing metric semantics (golden)."""
    stats = _reject_nodes(executed_strategy, non_empty=True)[-1].stats
    root = executed_strategy.root.stats
    assert {
        "total",
        "bad",
        "good",
        "risk",
        "lift_benchmark",
        "match_rate",
        "call_rate",
    } <= set(stats)

    assert stats["risk"] == pytest.approx(stats["bad"] / stats["total"])
    assert stats["match_rate"] == pytest.approx(stats["total"] / root["total"])
    assert stats["call_rate"] == pytest.approx(stats["bad"] / root["bad"])


def test_thresholds_are_interior_and_float_safe():
    """A narrow float range must not produce a zero step or crash."""
    from riskflow.core.rule import Threshold

    threshold = Threshold(bins=30)
    threshold.x, threshold.y = "rate", "target"
    threshold.data = pd.DataFrame(
        {"rate": [0.01 + i * 0.001 for i in range(50)], "target": [0] * 45 + [1] * 5}
    )

    values = threshold.thresholds
    assert len(values) == 29
    assert values == sorted(values)
    assert all(0.01 < value < 0.06 for value in values)


def test_thresholds_fall_back_to_unique_values():
    """A low-cardinality feature falls back to its interior unique values."""
    from riskflow.core.rule import Threshold

    threshold = Threshold(bins=30)
    threshold.x, threshold.y = "score", "target"
    threshold.data = pd.DataFrame({"score": [1, 2, 3], "target": [0, 1, 0]})

    assert threshold.thresholds == [2]


def test_threshold_without_data_raises_clearly():
    """Scanning before fitting must fail with an actionable message."""
    from riskflow.core.rule import Threshold

    threshold = Threshold()
    threshold.x, threshold.y = "score", "target"
    with pytest.raises(AttributeError, match="Threshold not prepared"):
        _ = threshold.thresholds


def test_threshold_best_respects_constraints(executed_strategy):
    """best() must return the argmax objective among the feasible candidates."""
    from riskflow.core.rule import Threshold

    threshold = _reject_nodes(executed_strategy)[0].set_threshold(Threshold(bins=10))
    found = threshold.best(
        x="score", y="target", sign=1, objective="bad_capture", max_percent=0.5, min_sample=30
    )

    assert found is not None
    assert found["objective"] == "bad_capture"
    assert found["count"] >= 30
    assert found["percent"] <= 0.5
    assert found["bad_capture"] == pytest.approx(found["bad"] / threshold.data["target"].sum())

    for candidate in threshold.thresholds:
        _, _, risk, percent = threshold.stat(candidate, sign=1)
        count = percent * len(threshold.data)
        if count >= 30 and percent <= 0.5:
            assert risk * count <= found["bad"] + 1e-9


def test_threshold_best_returns_none_when_infeasible(executed_strategy):
    """An impossible constraint must yield None rather than a bad suggestion."""
    from riskflow.core.rule import Threshold

    threshold = _reject_nodes(executed_strategy)[0].set_threshold(Threshold(bins=10))
    assert threshold.best(x="score", y="target", sign=1, max_percent=1e-9) is None


def test_threshold_best_rejects_unknown_objective(executed_strategy):
    """An unknown objective must raise ValueError instead of KeyError."""
    from riskflow.core.rule import Threshold

    threshold = _reject_nodes(executed_strategy)[0].set_threshold(Threshold(bins=10))
    with pytest.raises(ValueError, match="Invalid objective"):
        threshold.best(x="score", y="target", sign=1, objective="bogus")


def test_run_is_quiet_by_default(metadata, capsys):
    """Strategy.run must not print a progress bar unless asked to."""
    _run_single_reject(metadata, "score < 0")

    captured = capsys.readouterr()
    assert "%|" not in captured.err
    assert "%|" not in captured.out


def test_node_border_colors_have_a_single_source():
    """get_border_color must read config, keeping the rendered values unchanged."""
    from riskflow import config
    from riskflow.utils.helpers import get_border_color

    assert get_border_color("reject") == config.REJECT_NODE_COLOR == "rgb(255, 20, 147)"
    assert get_border_color("accept") == config.ACCEPT_NODE_COLOR == "rgb(0, 250, 154)"
    assert get_border_color("block") == config.BLOCK_NODE_COLOR == "rgb(0, 0, 255)"
    assert get_border_color("manual") == config.MANUAL_NODE_COLOR == "rgb(255, 127, 80)"

    with pytest.raises(ValueError, match="Unknown type"):
        get_border_color("unknown")


def test_plot_delegates_to_epage(executed_strategy):
    """plot() must return a working report page (it used to read a missing .stats)."""
    from riskflow.viz.charts import EPage

    assert isinstance(executed_strategy.plot(), EPage)


def test_etree_builds_tree_chart(executed_strategy):
    """etree must build the strategy tree chart (this path had no test coverage)."""
    from riskflow.viz.charts import ETree

    assert isinstance(executed_strategy.etree, ETree)


def test_to_tree_data_returns_data_for_collapsed_node(executed_strategy):
    """A collapsed node used to make __to_tree_data__ return None (latent bug)."""
    _reject_nodes(executed_strategy)[0].expanded = False

    data = executed_strategy.__to_tree_data__()

    assert data is not None
    assert data["children"], "collapsed node must still contribute node data"
    assert all(child is not None for child in data["children"])
