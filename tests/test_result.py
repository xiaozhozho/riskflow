"""Verify result computation invariants."""


def test_rule_result_constructor_no_side_effect(executed_strategy):
    """RuleResult.__init__ should not auto-compute; init() must be called explicitly."""
    from riskflow.core.result import RuleResult

    rr = RuleResult(executed_strategy, type="reject")
    assert rr.status == 0
    assert rr.data is None
    assert rr.edata is None
    assert rr.echarts is None


def test_rule_result_init_idempotent(executed_strategy):
    """Calling init() twice should be safe and return same status."""
    from riskflow.core.result import RuleResult

    rr = RuleResult(executed_strategy, type="reject")
    rr.init()
    status_after_first = rr.status
    rr.init()
    assert rr.status == status_after_first == 1


def test_rule_result_invalid_type_raises():
    """An unknown RuleResult type should raise ValueError, not AttributeError."""
    import pytest

    from riskflow.core.result import RuleResult

    rr = RuleResult(None, type="invalid_type")
    with pytest.raises(ValueError, match="Unknown RuleResult type"):
        rr.init()


def test_existing_stat_behavior(executed_strategy):
    """Existing Strategy.stat() should produce valid results."""
    # Already called by fixture: strategy.stat()
    result = executed_strategy.result
    assert result.param is not None
    assert result.root is not None
    assert result.reject is not None
    assert result.accept is not None
    assert result.manual is not None

    # Check root totals are non-zero
    assert result.root.data["total"] > 0
    assert result.root.data["bad"] >= 0
