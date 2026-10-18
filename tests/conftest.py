import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def sample_dataframe():
    """Create a minimal credit-risk sample DataFrame."""
    rng = np.random.default_rng(42)
    n = 200
    return pd.DataFrame(
        {
            "apply_date": pd.date_range("2024-01-01", periods=n, freq="D"),
            "user_id": [f"U{str(i).zfill(4)}" for i in range(n)],
            "score": rng.integers(300, 850, n),
            "age": rng.integers(18, 70, n),
            "target": rng.choice([0, 1], n, p=[0.9, 0.1]),
        }
    )


@pytest.fixture
def metadata(sample_dataframe):
    """Create a Metadata instance for testing."""
    from riskflow.core.metadata import Metadata

    return Metadata(
        data=sample_dataframe,
        on="apply_date",
        by="user_id",
        target="target",
        bad=1,
        nan=99999999,
    )


@pytest.fixture
def strategy(metadata):
    """Create a minimal Strategy with two reject rules."""
    from riskflow.core.strategy import Strategy

    s = Strategy(
        metadata=metadata,
        name="test_strategy",
        version="0.1.0",
        author="test",
    )

    n1 = s.create_node(
        tag="score < 400",
        parent=0,
        expr="score < 400",
        type="reject",
    )

    n1.add_rule(
        tag="score 400-450",
        expr="score >= 400 and score < 450",
        type="reject",
    )

    s.create_node(
        tag="accept remaining",
        parent=0,
        expr="1=1",
        type="accept",
    )

    return s


@pytest.fixture
def executed_strategy(strategy):
    """Return a strategy that has been run and stated."""
    strategy.run()
    strategy.stat()
    return strategy
