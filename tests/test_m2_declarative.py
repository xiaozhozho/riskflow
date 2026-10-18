"""Verify M2: declarative specs, build-time validation, decisions, and fingerprint."""

import duckdb
import pandas as pd
import pytest

SPEC = {
    "name": "card_v3",
    "version": "0.1",
    "author": "risk-policy",
    "min_sample": 20,
    "nodes": [
        {
            "id": 1,
            "parent": 0,
            "tag": "score < 400",
            "type": "reject",
            "expr": "score < 400",
            "owner": "policy",
            "note": "low score",
        },
        {
            "id": 2,
            "parent": 1,
            "tag": "score < 450",
            "type": "reject",
            "expr": "score >= 400 and score < 450",
        },
        {
            "id": 3,
            "parent": 2,
            "tag": "manual review",
            "type": "manual",
            "expr": "score >= 450 and score < 500",
        },
    ],
}


def _declarative(metadata, spec=None, **kwargs):
    """Build a strategy from a declarative specification."""
    from riskflow.core.strategy import Strategy

    return Strategy.from_dict(spec or SPEC, metadata, **kwargs)


def _programmatic(metadata):
    """Build the same strategy through the imperative API."""
    from riskflow.core.strategy import Strategy

    strategy = Strategy(
        metadata=metadata, name="card_v3", version="0.1", author="risk-policy", min_sample=20
    )
    strategy.create_node(
        tag="score < 400",
        identifier=1,
        parent=0,
        expr="score < 400",
        type="reject",
        owner="policy",
        note="low score",
    )
    strategy.create_node(
        tag="score < 450",
        identifier=2,
        parent=1,
        expr="score >= 400 and score < 450",
        type="reject",
    )
    strategy.create_node(
        tag="manual review",
        identifier=3,
        parent=2,
        expr="score >= 450 and score < 500",
        type="manual",
    )
    return strategy


def _node_stats(strategy):
    """Return every node's stats keyed by identifier."""
    return {f"{node.identifier}": dict(node.stats) for node in strategy.all_nodes()}


# ---------------------------------------------------------------- declarative


def test_from_dict_matches_programmatic_stats(metadata):
    """The declarative and imperative paths must produce identical metrics."""
    declarative = _declarative(metadata)
    declarative.run()
    declarative.stat()

    programmatic = _programmatic(metadata)
    programmatic.run()
    programmatic.stat()

    assert _node_stats(declarative) == _node_stats(programmatic)
    assert declarative.to_dict() == programmatic.to_dict()


def test_to_dict_round_trips_spec(metadata):
    """Serializing a declaratively built strategy must reproduce the spec."""
    strategy = _declarative(metadata)

    assert strategy.to_dict() == SPEC


def test_from_dict_creates_nodes_parent_first(metadata):
    """Nodes listed out of order must still be created correctly."""
    spec = {
        "nodes": [
            {"id": 7, "parent": 3, "tag": "deep", "type": "reject", "expr": "score < 380"},
            {"id": 3, "parent": 0, "tag": "shallow", "type": "reject", "expr": "score < 420"},
        ]
    }
    strategy = _declarative(metadata, spec=spec)

    assert strategy.parent(7).identifier == 3
    assert strategy.parent(3).identifier == 0


def test_to_dict_requires_integer_identifiers(metadata):
    """Auto-generated identifiers cannot be serialized, and must say so."""
    from riskflow.core.strategy import Strategy

    strategy = Strategy(metadata=metadata, name="auto", version="0", author="test")
    strategy.create_node(tag="auto id", parent=0, expr="score < 400", type="reject")

    with pytest.raises(ValueError, match="integer node identifiers"):
        strategy.to_dict()


@pytest.mark.parametrize(
    "spec, message",
    [
        (
            {"nome": "typo", "nodes": [{"id": 1, "parent": 0, "type": "reject", "expr": "x>1"}]},
            "Unknown strategy field",
        ),
        ({"nodes": []}, "non-empty 'nodes'"),
        ({"nodes": [{"parent": 0, "type": "reject", "expr": "score>1"}]}, "missing field"),
        (
            {
                "nodes": [
                    {"id": 1, "parent": 0, "type": "reject", "expr": "score>1"},
                    {"id": 1, "parent": 0, "type": "reject", "expr": "score<9"},
                ]
            },
            "Duplicate node id",
        ),
        (
            {"nodes": [{"id": 1, "parent": 99, "type": "reject", "expr": "score>1"}]},
            "parent 99 does not exist",
        ),
        (
            {
                "nodes": [
                    {"id": 1, "parent": 2, "type": "reject", "expr": "score>1"},
                    {"id": 2, "parent": 1, "type": "reject", "expr": "score<9"},
                ]
            },
            "Cycle",
        ),
        (
            {"nodes": [{"id": 1, "parent": 0, "type": "reject", "expr": "score>1", "sql": "s"}]},
            "mutually exclusive",
        ),
        ({"nodes": [{"id": 1, "parent": 0, "type": "reject"}]}, "'expr' or 'sql' is required"),
        ({"nodes": [{"id": 1, "parent": 0, "type": "review", "expr": "score>1"}]}, "unknown type"),
        (
            {"nodes": [{"id": 1, "parent": 0, "type": "reject", "expr": "score>1", "tree": "x"}]},
            "reserved for internal use",
        ),
    ],
)
def test_spec_validation_rejects_bad_input(metadata, spec, message):
    """Every malformed specification must fail at build time with a clear reason."""
    with pytest.raises(ValueError, match=message):
        _declarative(metadata, spec=spec)


@pytest.mark.parametrize(
    "expr",
    [
        "score > 1; drop table metaview",
        "read_csv('/etc/passwd') = ''",
        "1 = 1 or (select 1)",
        "score > 1 -- comment",
        "score > 1 /* comment */",
        "score > 1 or getenv('HOME') = ''",
        "score > 1 or glob('/*')",
    ],
)
def test_validate_expr_blocks_injection(expr):
    """Expression guards must reject statement, file, network and shell escapes."""
    from riskflow.core.schema import validate_expr

    with pytest.raises(ValueError):
        validate_expr(expr)


@pytest.mark.parametrize(
    "expr",
    [
        "score >= 400 and score < 450",
        "coalesce(score, 0) > 400",
        "score in (300, 400, 500)",
    ],
)
def test_validate_expr_accepts_legitimate_expressions(expr):
    """Ordinary filter expressions must pass the guards untouched."""
    from riskflow.core.schema import validate_expr

    assert validate_expr(f"  {expr}  ") == expr


def test_from_dict_dry_run_catches_unknown_column(metadata):
    """A typo in a column name must fail while building, not while running."""
    spec = {"nodes": [{"id": 1, "parent": 0, "type": "reject", "expr": "unknown_col > 1"}]}

    with pytest.raises(ValueError, match="unknown_col"):
        _declarative(metadata, spec=spec)


def test_validation_sandbox_blocks_external_access():
    """The dry-run connection must be unable to read files even if asked to."""
    sandbox = duckdb.connect(config={"enable_external_access": "false"})
    try:
        with pytest.raises(duckdb.Error):
            sandbox.sql("select * from read_csv('/etc/hosts')").fetchall()
    finally:
        sandbox.close()


def test_json_and_yaml_round_trip(metadata):
    """JSON and YAML representations must reload into the same specification."""
    from riskflow.core.strategy import Strategy

    strategy = _declarative(metadata)

    assert Strategy.from_json(strategy.to_json(), metadata).to_dict() == SPEC
    assert Strategy.from_yaml(strategy.to_yaml(), metadata).to_dict() == SPEC


def test_to_file_and_from_file_dispatch_on_suffix(metadata, tmp_path):
    """Specification files must be written and reloaded by suffix."""
    from riskflow.core.strategy import Strategy

    strategy = _declarative(metadata)
    for suffix in (".json", ".yaml"):
        target = strategy.to_file(tmp_path / "nested" / f"card{suffix}")
        assert target.exists()
        reloaded = Strategy.from_file(target, metadata)
        assert reloaded.to_dict() == SPEC

    with pytest.raises(ValueError, match="Unsupported specification suffix"):
        strategy.to_file(tmp_path / "card.txt")


# ----------------------------------------------------------- fingerprint


def test_fingerprint_is_stable_and_settings_sensitive(metadata):
    """The digest must be reproducible and react to rule settings."""
    baseline = _declarative(metadata).fingerprint()

    assert baseline == _declarative(metadata).fingerprint()
    assert baseline != _declarative(metadata, spec={**SPEC, "min_sample": 21}).fingerprint()

    changed = {**SPEC, "nodes": [dict(node) for node in SPEC["nodes"]]}
    changed["nodes"][0]["expr"] = "score < 380"
    assert baseline != _declarative(metadata, spec=changed).fingerprint()

    assert _declarative(metadata).fingerprint(detail=True)["digest"] == baseline


def test_fingerprint_is_data_sensitive(metadata):
    """A different sample must produce a different digest."""
    from riskflow.core.metadata import Metadata

    smaller = Metadata(
        data=metadata.data.head(50),
        on=metadata.on,
        by=metadata.by,
        target=metadata.target,
        bad=metadata.bad,
        nan=metadata.nan,
    )

    assert _declarative(metadata).fingerprint() != _declarative(smaller).fingerprint()


# ------------------------------------------------------------- decisions


def test_decisions_assigns_every_row_exactly_once(metadata):
    """Decision attribution must be total and consistent with node statistics."""
    strategy = _declarative(metadata)
    strategy.run()
    strategy.stat()

    decisions = strategy.decisions()

    assert len(decisions) == len(metadata.data)
    counts = decisions["rule_id"].value_counts().to_dict()
    for node in strategy.all_nodes():
        if node.identifier == 0:
            continue
        assert counts.get(f"{node.identifier}", 0) == node.stats["total"]
    assert sum(counts.values()) == len(decisions)


def test_decisions_never_assigns_an_empty_rule(metadata):
    """A rule matching nothing must stay out of the attribution entirely."""
    spec = {**SPEC, "nodes": [dict(node) for node in SPEC["nodes"]]}
    spec["nodes"].append({"id": 4, "parent": 3, "type": "reject", "expr": "score < 0"})
    strategy = _declarative(metadata, spec=spec)
    strategy.run()
    strategy.stat()

    decisions = strategy.decisions()

    assert strategy.get_nodes_or_stats(type="reject")[0].stats["total"] > 0
    assert (strategy.get_node(4).stats["total"]) == 0
    assert "4" not in set(decisions["rule_id"])
    assert len(decisions) == len(metadata.data)


def test_decisions_requires_execution(metadata):
    """Attribution before run() must fail the same way stat() does."""
    strategy = _declarative(metadata)

    with pytest.raises(AttributeError, match="not been fully executed"):
        strategy.decisions()


# --------------------------------------------------------------- to_frame


def test_result_to_frame_has_one_row_per_node(metadata):
    """The long table must carry identity, fingerprint, and node metrics."""
    strategy = _declarative(metadata)
    strategy.run()
    strategy.stat()

    frame = strategy.result.to_frame()

    assert len(frame) == 3
    assert {
        "strategy",
        "fingerprint",
        "node_id",
        "node_total",
        "node_risk",
        "node_reliable",
    } <= set(frame.columns)
    assert set(frame["fingerprint"]) == {strategy.fingerprint()}
    assert set(frame["strategy"]) == {"card_v3"}

    row = frame[frame["node_id"] == "2"].iloc[0]
    assert row["node_total"] > 0
    assert row["node_risk"] == pytest.approx(row["node_bad"] / row["node_total"])
    assert row["node_reliable"] == (row["node_total"] >= strategy.get_min_sample())


def test_result_to_frame_is_empty_safe(metadata):
    """A strategy without rules must yield an empty frame with the right columns."""
    from riskflow.core.strategy import Strategy

    strategy = Strategy(metadata=metadata, name="empty", version="0", author="test")
    strategy.run()
    strategy.stat()

    frame = strategy.result.to_frame()

    assert frame.empty
    assert "node_id" in frame.columns
    assert isinstance(strategy.result.to_frame(), pd.DataFrame)
