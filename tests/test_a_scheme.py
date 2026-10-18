"""Scheme-A regression: block chain semantics, numeric ordering, headless runs."""

import inspect

import pandas as pd


def _strategy_with_block(metadata):
    """Root -> reject(1) -> block(2) -> accept(3) chain."""
    from riskflow.core.strategy import Strategy

    s = Strategy(metadata=metadata, name="scheme_a", version="1", author="test")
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


def test_block_intercepts_and_passes_remainder(metadata):
    """BLOCK must subtract its slice and pass the remainder downstream."""
    s = _strategy_with_block(metadata)
    s.run()

    block = s.get_node(2)
    accept = s.get_node(3)
    assert block.block.shape[0] + block.output.shape[0] == block.input.shape[0]
    assert accept.input.shape[0] == block.output.shape[0]

    s.stat()
    assert block.stats["total"] == block.block.shape[0]
    decisions = s.decisions()
    counts = decisions["rule_type"].value_counts().to_dict()
    assert counts.get("block", 0) == block.stats["total"]
    assert sum(counts.values()) == len(metadata)

    summary = s.portfolio_summary()
    total_rate = (
        summary.approve_rate + summary.reject_rate + summary.manual_rate + summary.block_rate
    )
    assert (
        total_rate
        == summary.approve_rate + summary.reject_rate + summary.manual_rate + summary.block_rate
    )
    assert abs(total_rate - 1.0) < 1e-9
    assert summary.block_rate > 0


def test_decisions_use_numeric_id_order(metadata):
    """Sibling intercepts matching the same rows go to the smaller numeric id."""
    from riskflow.core.strategy import Strategy

    s = Strategy(metadata=metadata, name="order", version="1", author="test")
    s.create_node(tag="second", identifier=2, parent=0, expr="score < 500", type="reject")
    s.create_node(tag="tenth", identifier=10, parent=0, expr="score < 500", type="reject")
    s.run()
    s.stat(include_charts=False)

    decisions = s.decisions()
    matched = decisions[decisions["rule_id"] != "0"]
    assert len(matched) > 0
    # Lexical str sort would attribute to "10" ("1" < "2"); numeric puts "2" first.
    assert set(matched["rule_id"].unique()) == {"2"}


def test_stat_headless_matches_full(metadata):
    """stat(include_charts=False) keeps metrics, skips only charts."""
    full = _strategy_with_block(metadata)
    full.run()
    full.stat()

    headless = _strategy_with_block(metadata.copy())
    headless.run()
    headless.stat(include_charts=False)

    for key in ("node_num", "total", "bad", "risk", "match_rate", "call_rate"):
        assert headless.result.reject.data[key] == full.result.reject.data[key]
    assert headless.result.block.data["total"] == full.result.block.data["total"]
    assert headless.result.block.echarts == ()
    assert headless.result.block.edata is None
    assert headless.portfolio_summary() == full.portfolio_summary()


def test_threshold_fit_without_chart(executed_strategy):
    """Threshold.fit(with_chart=False) defers pyecharts construction."""
    from riskflow.core.rule import Threshold

    node = executed_strategy.get_nodes_or_stats(type="reject")[0]
    threshold = node.set_threshold(Threshold(bins=10))
    threshold.fit("score", "target", with_chart=False)
    assert threshold.chart is None
    assert threshold.chart_data is not None

    from riskflow.viz.charts import ELine

    chart = ELine(data=threshold.chart_data, title="lazy", subtitle="")
    assert chart is not None


def test_metadata_add_nonmutating(metadata):
    """add(inplace=False)/merged()/+ must leave the original untouched."""
    extra = pd.DataFrame({"user_id": metadata.data["user_id"], "extra_feat": 1.0})
    before_cols = list(metadata.data.columns)
    before_rows = len(metadata)

    dup = metadata.add(extra, by="user_id", inplace=False)
    assert list(metadata.data.columns) == before_cols
    assert "extra_feat" in dup.data.columns

    merged = metadata.merged(extra, by="user_id")
    assert list(metadata.data.columns) == before_cols
    assert "extra_feat" in merged.data.columns

    incremental = pd.DataFrame(
        {
            "apply_date": pd.date_range("2024-08-01", periods=3, freq="D"),
            "user_id": ["N0001", "N0002", "N0003"],
            "score": [600, 610, 620],
            "target": [0, 0, 1],
        }
    )
    grown = metadata + incremental
    assert len(metadata) == before_rows
    assert len(grown) == before_rows + 3


def test_database_supports_bound_params():
    """select/execute helpers must accept bind parameters (no f-string SQL)."""
    from riskflow.io.database import Database

    assert "params" in inspect.signature(Database.select_by_sql).parameters
    assert "params" in inspect.signature(Database.execute_sql).parameters


def test_border_color_accepts_rule_type():
    """get_border_color must handle RuleType enums as well as plain strings."""
    from riskflow.enums import RuleType
    from riskflow.utils.helpers import get_border_color

    assert get_border_color(RuleType.BLOCK) == get_border_color("block")
    assert get_border_color(RuleType.REJECT) == get_border_color("reject")
