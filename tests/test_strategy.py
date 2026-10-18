"""Verify strategy-level invariants."""


def test_epage_is_a_property(executed_strategy):
    """epage should be a property descriptor, not a plain attribute."""
    # Access the property to confirm it works
    prop_page = executed_strategy.epage
    assert prop_page is not None

    # Getting it again should return a fresh page (property, not cached)
    prop_page2 = executed_strategy.epage
    assert prop_page2 is not None

    # The property descriptor should live on the class, not the instance
    from riskflow.core.strategy import Strategy

    assert isinstance(Strategy.__dict__["epage"], property)


def test_strategy_run(executed_strategy):
    """A basic strategy should run and produce stats."""
    assert executed_strategy.status == 1
    assert executed_strategy.result is not None
    assert executed_strategy.result.root is not None
    assert executed_strategy.root.stats["total"] > 0
