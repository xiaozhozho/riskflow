"""Migration tests for the local SQLite application store."""

from __future__ import annotations

import sqlite3

from riskflow.adapters.persistence.migrations import (
    EXISTING_SCHEMA_SQL,
    apply_migrations,
)
from riskflow.application.store import AppStore


def test_apply_migrations_creates_identity_and_library_tables(tmp_path) -> None:
    db = tmp_path / "app.db"

    version = apply_migrations(db)

    assert version >= 2
    with sqlite3.connect(db) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        run_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(backtest_runs)").fetchall()
        }
    assert {
        "users",
        "user_sessions",
        "rule_library",
        "strategies",
        "strategy_versions",
        "datasets",
        "audit_logs",
        "schema_migrations",
    }.issubset(tables)
    assert {"owner_user_id", "strategy_version_id", "dataset_id"}.issubset(run_columns)


def test_apply_migrations_preserves_legacy_draft(tmp_path) -> None:
    db = tmp_path / "legacy.db"
    with sqlite3.connect(db) as conn:
        conn.executescript(EXISTING_SCHEMA_SQL)
        conn.execute(
            """
            INSERT INTO policy_drafts
                (id, name, version, revision, status, spec_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "draft_legacy",
                "旧版策略",
                "1.0.0",
                3,
                "draft",
                '{"name":"旧版策略","version":"1.0.0","nodes":[],"min_sample":30}',
                "2026-01-01T00:00:00",
                "2026-01-01T00:00:00",
            ),
        )

    apply_migrations(db)

    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "SELECT name, revision, owner_user_id FROM policy_drafts WHERE id = ?",
            ("draft_legacy",),
        ).fetchone()
    assert row == ("旧版策略", 3, None)


def test_apply_migrations_is_idempotent(tmp_path) -> None:
    db = tmp_path / "app.db"

    first = apply_migrations(db)
    second = apply_migrations(db)

    assert second == first
    with sqlite3.connect(db) as conn:
        history = conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
    assert [row[0] for row in history] == list(range(1, first + 1))


def test_app_store_reuses_migrated_database(tmp_path) -> None:
    db = tmp_path / "app.db"
    first = AppStore(db)
    draft_id = first.list_drafts()[0]["id"]

    second = AppStore(db)

    assert second.get_draft(draft_id).id == draft_id
    with sqlite3.connect(db) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    assert version >= 2
