"""P0 backtest features: enums/metrics, result, metadata, analytics."""


def test_rule_type_helpers():
    """RuleType helpers must normalize strings and expose terminal semantics."""
    from riskflow.enums import RuleType, coerce_rule_type

    assert RuleType("reject") == "reject"
    assert coerce_rule_type("REJECT") == RuleType.REJECT
    assert RuleType.REJECT.is_intercept and not RuleType.REJECT.is_terminal
    assert RuleType.ACCEPT.is_terminal
