"""Verify rule node behavior."""


def test_rule_stats_is_single_dict():
    """Rule.__init__ should only assign self.stats = dict() once."""
    from riskflow.core.rule import Rule

    r = Rule(tag="test", identifier=1, expr="score < 500")
    assert isinstance(r.stats, dict)
    assert r.stats == {}


def test_rule_plot_emits_deprecation_warning():
    """Rule.plot() should emit DeprecationWarning."""
    import warnings

    from riskflow.core.rule import Rule

    r = Rule(tag="test", identifier=1, expr="score < 500")
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        r.plot()
        deprecations = [x for x in w if issubclass(x.category, DeprecationWarning)]
        assert len(deprecations) >= 1
