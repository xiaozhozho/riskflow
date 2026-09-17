"""P1 governance: portfolio facade, topology guard, diff, registry, lineage."""


def test_portfolio_summary_rates_sum_to_one(executed_strategy):
    """Portfolio rates from decisions attribution must sum to 1."""
    s = executed_strategy.portfolio_summary()
    total_rate = s.approve_rate + s.reject_rate + s.manual_rate + s.block_rate
    assert abs(total_rate - 1.0) < 1e-9
    assert s.total == len(executed_strategy.metadata.data)


def test_non_leaf_terminal_warns(metadata):
    """An accept node with children must warn at stat() time (chain still runs)."""
    import pytest

    from riskflow.core.strategy import Strategy

    s = Strategy(metadata=metadata, name="x", version="0", author="t")
    accept = s.create_node(tag="accept all", parent=0, expr="1=1", type="accept")
    s.create_node(tag="child", parent=accept.identifier, expr="score < 400", type="reject")
    s.run()
    with pytest.warns(UserWarning, match="leaves"):
        s.stat()


def test_strategy_diff_detects_change(metadata):
    """diff() must report added, removed, and changed nodes."""
    from riskflow.core.strategy import Strategy

    left = Strategy(metadata=metadata, name="a", version="1", author="t")
    left.create_node(tag="r1", identifier=1, parent=0, expr="score < 400", type="reject")
    right = Strategy(metadata=metadata, name="a", version="2", author="t")
    right.create_node(tag="r1", identifier=1, parent=0, expr="score < 380", type="reject")
    right.create_node(tag="r2", identifier=2, parent=1, expr="age < 25", type="reject")

    diff = left.diff(right)
    assert diff["added"] == [2]
    assert diff["removed"] == []
    assert [change["id"] for change in diff["changed"]] == [1]


def test_run_registry_round_trip(executed_strategy, tmp_path):
    """Logged runs must be listed by fingerprint and reloadable."""
    from riskflow.core.registry import RunRegistry

    registry = RunRegistry(tmp_path / "runs")
    frame = executed_strategy.result.to_frame()
    location = registry.log(frame, {"note": "policy review"})
    assert location.exists()
    runs = registry.list_runs()
    assert set(runs["fingerprint"]) == {executed_strategy.fingerprint()}
    reloaded = registry.load(runs.iloc[0]["run_id"])
    assert len(reloaded) == len(frame)
