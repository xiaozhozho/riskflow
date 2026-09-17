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
