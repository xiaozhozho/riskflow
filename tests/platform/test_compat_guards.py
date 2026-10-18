"""Regression guards for legacy Strategy compatibility behavior."""

from __future__ import annotations

import pandas as pd

from riskflow import Metadata, Strategy


def _metadata(scores: list[int], targets: list[float]) -> Metadata:
    return Metadata(
        data=pd.DataFrame(
            {
                "apply_date": pd.date_range("2024-01-01", periods=len(scores), freq="D"),
                "customer_id": [f"c{i}" for i in range(len(scores))],
                "score": scores,
                "Y": targets,
            }
        ),
        on="apply_date",
        by="customer_id",
        target="Y",
        bad=1,
    )


def test_legacy_unknown_label_is_not_counted_as_good() -> None:
    metadata = _metadata([100, 200, 300], [1.0, float("nan"), 0.0])
    strategy = Strategy(metadata=metadata, name="guard", version="1")
    strategy.create_node(
        tag="none",
        identifier=1,
        parent=0,
        expr="score < 0",
        type="reject",
    )
    strategy.run()
    strategy.stat(include_charts=False)
    assert strategy.root.stats["total"] == 3
    assert strategy.root.stats["bad"] == 1
    assert strategy.root.stats["good"] == 1
    assert strategy.root.stats["unknown"] == 1
    assert strategy.root.stats["risk"] == 0.5


def test_legacy_fingerprint_is_content_sensitive() -> None:
    left = Strategy(
        metadata=_metadata([100, 200, 300], [1.0, 0.0, 0.0]),
        name="fingerprint",
        version="1",
    )
    right = Strategy(
        metadata=_metadata([300, 200, 100], [0.0, 0.0, 1.0]),
        name="fingerprint",
        version="1",
    )
    assert left.fingerprint() != right.fingerprint()
