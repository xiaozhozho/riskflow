"""P0 backtest features: enums/metrics, result, metadata, analytics."""


def test_rule_type_helpers():
    """RuleType helpers must normalize strings and expose terminal semantics."""
    from riskflow.enums import RuleType, coerce_rule_type

    assert RuleType("reject") == "reject"
    assert coerce_rule_type("REJECT") == RuleType.REJECT
    assert RuleType.REJECT.is_intercept and not RuleType.REJECT.is_terminal
    assert RuleType.ACCEPT.is_terminal


def test_result_block_and_portfolio(executed_strategy):
    """Result must expose block and portfolio views with rates summing to 1."""
    assert executed_strategy.result.block is not None
    assert executed_strategy.result.portfolio is not None
    s = executed_strategy.result.summary()
    total_rate = s.approve_rate + s.reject_rate + s.manual_rate + s.block_rate
    assert abs(total_rate - 1.0) < 1e-9
    assert executed_strategy.result.to_frame().shape[0] >= 3


def test_metadata_validation(sample_dataframe):
    """Metadata must reject missing key columns at build time."""
    import pytest

    from riskflow.core.metadata import Metadata

    with pytest.raises(ValueError, match="missing_col"):
        Metadata(data=sample_dataframe, on="missing_col", by="user_id", target="target")


def test_metadata_lineage_and_split(metadata):
    """add() must record lineage; split_by_time sizes must sum to total."""
    import pandas as pd

    extra = pd.DataFrame(
        {"user_id": metadata.data["user_id"], "extra_feat": 1.0}
    )
    before = len(metadata.lineage)
    metadata.add(extra, by="user_id")
    assert len(metadata.lineage) > before
    assert "extra_feat" in metadata.data.columns

    splits = metadata.split_by_time(train_end="2024-03-01", valid_end="2024-05-01")
    assert set(splits) == {"train", "valid", "oot"}
    total = sum(len(part) for part in splits.values())
    assert total == len(metadata)


def test_bad_definition(sample_dataframe):
    """BadDefinition must map DPD>=threshold to bad within MOB window."""
    import numpy as np

    from riskflow.core.bad_definition import BadDefinition

    df = sample_dataframe.copy()
    rng = np.random.default_rng(7)
    df["dpd"] = rng.integers(0, 90, len(df))
    df["mob"] = rng.integers(1, 12, len(df))
    spec = BadDefinition(name="MOB6_30plus", dpd_col="dpd", mob_col="mob", dpd_threshold=30)
    y = spec.apply(df)
    assert set(y.dropna().unique()) <= {0, 1}
    assert ((df["dpd"] >= 30) == (y == 1)).all()


def test_univariate_woe_iv(sample_dataframe):
    """WOE/IV table must expose bin stats and a non-negative IV."""
    import numpy as np

    from riskflow.core.univariate import psi_score, woe_iv_table

    df = sample_dataframe.copy()
    df["target"] = (df["score"] < 450).astype(int)
    table = woe_iv_table(df, x="score", y="target", n_bins=5)
    assert {"bin", "total", "bad", "risk", "woe", "iv_contrib"} <= set(table.columns)
    assert table.attrs["iv"] >= 0
    assert table.attrs["ks"] > 0.5
    assert psi_score(df["score"], df["score"]) < 1e-9


def test_model_metrics_signal_vs_noise():
    """AUC must separate signal from noise; calibration rows must sum."""
    import numpy as np

    from riskflow.core.model_metrics import calibration_table, classification_metrics

    rng = np.random.default_rng(11)
    y = rng.choice([0, 1], 500, p=[0.8, 0.2])
    noise = rng.random(500)
    signal = np.clip(y + rng.normal(0, 0.3, 500), 0, 1)
    assert classification_metrics(y, noise)["auc"] == abs(classification_metrics(y, noise)["auc"])
    assert abs(classification_metrics(y, noise)["auc"] - 0.5) < 0.1
    assert classification_metrics(y, signal)["auc"] > 0.7
    cal = calibration_table(y, signal, n_bins=5)
    assert cal["total"].sum() == 500


def test_segment_report_sums(metadata):
    """Segment totals must reconcile with the sample."""
    from riskflow.core.segments import segment_report

    df = metadata.data.copy()
    df["age_band"] = (df["age"] >= 40).map({True: "40+", False: "<40"})
    report = segment_report(df, segment_cols=["age_band"], target="target", bad=1)
    assert report["total"].sum() == len(df)
    assert report["bad"].sum() == (df["target"] == 1).sum()


def test_compare_strategies(metadata):
    """Swap confusion must cover every sample exactly once."""
    from riskflow.core.compare import compare_strategies
    from riskflow.core.strategy import Strategy

    def _build(expr):
        s = Strategy(metadata=metadata, name="c", version="1", author="t")
        s.create_node(tag="r", identifier=1, parent=0, expr=expr, type="reject")
        s.run()
        s.stat()
        return s

    out = compare_strategies(_build("score < 400"), _build("score < 450"))
    assert out["confusion"].to_numpy().sum() == len(metadata)
    assert set(out["delta"]) >= {"reject_rate", "remaining_risk"}


def test_profit_scan_monotonic():
    """Higher cutoffs must not approve more; best cutoff must be feasible."""
    import numpy as np

    from riskflow.core.profit import best_cutoff, cutoff_scan

    rng = np.random.default_rng(13)
    y = rng.choice([0, 1], 1000, p=[0.9, 0.1])
    scores = np.clip(700 - y * 150 + rng.normal(0, 40, 1000), 300, 850)
    curve = cutoff_scan(y, scores, thresholds=[400, 500, 600])
    assert curve["approval_rate"].is_monotonic_decreasing
    best = best_cutoff(y, scores, thresholds=[400, 500, 600])
    assert best["threshold"] in [400, 500, 600]
