"""Versioned SQLite schema migrations for the local RiskFlow application."""

from __future__ import annotations

import datetime as dt
import shutil
import sqlite3
from pathlib import Path

EXISTING_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS policy_drafts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    revision INTEGER NOT NULL,
    status TEXT NOT NULL,
    spec_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policy_versions (
    id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    spec_json TEXT NOT NULL,
    spec_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(draft_id, revision)
);
CREATE TABLE IF NOT EXISTS policy_proposals (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    draft_id TEXT NOT NULL,
    base_revision INTEGER NOT NULL,
    operations_json TEXT NOT NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    applied_revision INTEGER
);
CREATE TABLE IF NOT EXISTS backtest_runs (
    id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    spec_json TEXT NOT NULL,
    sample_id TEXT NOT NULL,
    config_json TEXT NOT NULL,
    status TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    result_json TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS agent_sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    draft_id TEXT NOT NULL,
    last_run_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    decision TEXT NOT NULL,
    comment TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

VERSION_2_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'business')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'disabled')),
    must_change_password INTEGER NOT NULL DEFAULT 1,
    last_login_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS user_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    user_agent TEXT NOT NULL DEFAULT '',
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS rule_library (
    id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '通用',
    action TEXT NOT NULL
        CHECK (action IN ('accept', 'reject', 'block', 'manual', 'pass')),
    condition_json TEXT NOT NULL,
    expr TEXT,
    reason_code TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    visibility TEXT NOT NULL DEFAULT 'private'
        CHECK (visibility IN ('private', 'shared')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'archived')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS strategies (
    id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    in_library INTEGER NOT NULL DEFAULT 0,
    visibility TEXT NOT NULL DEFAULT 'private'
        CHECK (visibility IN ('private', 'shared')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'retired')),
    current_version_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS strategy_versions (
    id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL REFERENCES strategies(id),
    version TEXT NOT NULL,
    revision INTEGER NOT NULL,
    spec_json TEXT NOT NULL,
    spec_hash TEXT NOT NULL,
    source_draft_id TEXT NOT NULL,
    source_revision INTEGER NOT NULL,
    created_by_user_id TEXT NOT NULL REFERENCES users(id),
    created_by_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(strategy_id, version)
);
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    format TEXT NOT NULL
        CHECK (format IN ('sqlite', 'csv', 'pickle', 'excel')),
    original_filename TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    normalized_path TEXT NOT NULL,
    normalized_table TEXT NOT NULL DEFAULT 'dataset_data',
    source_name TEXT NOT NULL DEFAULT '',
    available_sources_json TEXT NOT NULL DEFAULT '[]',
    checksum_sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    column_count INTEGER NOT NULL DEFAULT 0,
    target_column TEXT NOT NULL DEFAULT 'Y',
    key_column TEXT NOT NULL DEFAULT 'customer_id',
    split_column TEXT NOT NULL DEFAULT 'sample_split',
    schema_json TEXT NOT NULL DEFAULT '[]',
    profile_json TEXT NOT NULL DEFAULT '{}',
    quality_json TEXT NOT NULL DEFAULT '{}',
    visibility TEXT NOT NULL DEFAULT 'private'
        CHECK (visibility IN ('private', 'shared')),
    status TEXT NOT NULL DEFAULT 'processing'
        CHECK (status IN ('processing', 'ready', 'error', 'deleted')),
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    actor_user_id TEXT,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_users_status ON users(status, deleted_at);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions(user_id, revoked_at);
CREATE INDEX IF NOT EXISTS idx_rules_owner_visibility
    ON rule_library(owner_user_id, visibility);
CREATE INDEX IF NOT EXISTS idx_strategies_owner_library
    ON strategies(owner_user_id, in_library);
CREATE INDEX IF NOT EXISTS idx_strategy_versions_strategy
    ON strategy_versions(strategy_id, created_at);
CREATE INDEX IF NOT EXISTS idx_datasets_owner_visibility
    ON datasets(owner_user_id, visibility);
"""

VERSION_3_SQL = """
CREATE TABLE IF NOT EXISTS version_approvals (
    id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    version_id TEXT NOT NULL,
    version_hash TEXT NOT NULL,
    reviewer_user_id TEXT NOT NULL,
    reviewer_name TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
    comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_version_approvals_version
    ON version_approvals(version_id, created_at);
"""

VERSION_4_SQL = """
CREATE TABLE IF NOT EXISTS report_snapshots (
    id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    strategy_id TEXT,
    strategy_version_id TEXT,
    title TEXT NOT NULL,
    template TEXT NOT NULL,
    visibility TEXT NOT NULL DEFAULT 'private',
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS report_comments (
    id TEXT PRIMARY KEY,
    report_id TEXT NOT NULL REFERENCES report_snapshots(id),
    user_id TEXT NOT NULL,
    user_name TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS report_schedules (
    id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL,
    report_id TEXT NOT NULL REFERENCES report_snapshots(id),
    name TEXT NOT NULL,
    cadence TEXT NOT NULL,
    recipients_json TEXT NOT NULL DEFAULT '[]',
    enabled INTEGER NOT NULL DEFAULT 1,
    last_generated_at TEXT,
    next_run_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_owner_visibility
    ON report_snapshots(owner_user_id, visibility);
CREATE INDEX IF NOT EXISTS idx_report_comments_report
    ON report_comments(report_id, created_at);
CREATE INDEX IF NOT EXISTS idx_report_schedules_owner
    ON report_schedules(owner_user_id, enabled);
"""

VERSION_5_SQL = """
CREATE TABLE IF NOT EXISTS teams (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    owner_user_id TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS team_members (
    team_id TEXT NOT NULL REFERENCES teams(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    member_role TEXT NOT NULL DEFAULT 'member',
    created_at TEXT NOT NULL,
    PRIMARY KEY(team_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_team_members_user ON team_members(user_id);
"""

MIGRATIONS: list[tuple[int, str]] = [
    (1, EXISTING_SCHEMA_SQL),
    (2, VERSION_2_SQL),
    (3, VERSION_3_SQL),
    (4, VERSION_4_SQL),
    (5, VERSION_5_SQL),
]

TARGET_VERSION = max(version for version, _ in MIGRATIONS)

EXTRA_COLUMNS: dict[str, dict[str, str]] = {
    "policy_drafts": {"owner_user_id": "TEXT"},
    "users": {
        "can_review": "INTEGER NOT NULL DEFAULT 0",
        "can_view_sensitive": "INTEGER NOT NULL DEFAULT 0",
    },
    "agent_sessions": {
        "owner_user_id": "TEXT",
        "dataset_id": "TEXT",
    },
    "backtest_runs": {
        "spec_json": "TEXT NOT NULL DEFAULT '{}'",
        "owner_user_id": "TEXT",
        "strategy_version_id": "TEXT",
        "dataset_id": "TEXT",
        "triggered_by_name": "TEXT",
    },
    "approvals": {
        "reviewer_user_id": "TEXT",
        "strategy_version_id": "TEXT",
    },
    "strategy_versions": {
        "review_status": "TEXT NOT NULL DEFAULT 'draft'",
        "submitted_at": "TEXT",
        "submitted_by_user_id": "TEXT",
        "approved_at": "TEXT",
        "approved_by_user_id": "TEXT",
        "approved_by_name": "TEXT",
        "approval_comment": "TEXT NOT NULL DEFAULT ''",
    },
    "datasets": {
        "label_spec_json": "TEXT NOT NULL DEFAULT '{}'",
        "field_mapping_json": "TEXT NOT NULL DEFAULT '{}'",
        "sensitive_columns_json": "TEXT NOT NULL DEFAULT '[]'",
        "contract_status": "TEXT NOT NULL DEFAULT 'draft'",
        "contract_confirmed_at": "TEXT",
        "contract_confirmed_by_user_id": "TEXT",
        "auto_generated_json": "TEXT NOT NULL DEFAULT '[]'",
        "data_version": "INTEGER NOT NULL DEFAULT 1",
        "team_id": "TEXT",
    },
    "rule_library": {"team_id": "TEXT"},
    "strategies": {"team_id": "TEXT"},
    "report_snapshots": {"team_id": "TEXT"},
}


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _read_version(conn: sqlite3.Connection) -> int:
    has_migrations = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    if has_migrations:
        row = conn.execute("SELECT max(version) FROM schema_migrations").fetchone()
        return int(row[0] or 0)
    row = conn.execute("PRAGMA user_version").fetchone()
    return int(row[0] or 0)


def _backup_if_needed(path: Path, current_version: int) -> None:
    if current_version >= TARGET_VERSION or not path.exists() or path.stat().st_size == 0:
        return
    backup_dir = path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    suffix = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup = backup_dir / f"{path.stem}_{suffix}{path.suffix}"
    shutil.copy2(path, backup)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    for table, columns in EXTRA_COLUMNS.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for name, definition in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def apply_migrations(path: str | Path) -> int:
    """Apply pending migrations and return the current schema version."""
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        with sqlite3.connect(db_path) as probe:
            current_version = _read_version(probe)
        _backup_if_needed(db_path, current_version)

    with sqlite3.connect(db_path, timeout=30) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """)
        applied = {
            int(row[0]) for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        for version, sql in MIGRATIONS:
            if version in applied:
                continue
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (version, _now()),
            )
        _ensure_columns(conn)
        conn.executescript("""
            CREATE INDEX IF NOT EXISTS idx_runs_strategy_version
                ON backtest_runs(strategy_version_id, completed_at);
            CREATE INDEX IF NOT EXISTS idx_runs_dataset
                ON backtest_runs(dataset_id, completed_at);
            UPDATE users SET can_review = 1 WHERE role = 'admin';
            UPDATE users SET can_view_sensitive = 1 WHERE role = 'admin';
            UPDATE datasets
            SET contract_status = 'confirmed'
            WHERE status = 'ready' AND contract_status = 'draft';
            """)
        conn.execute(f"PRAGMA user_version={TARGET_VERSION}")
        conn.commit()
    return TARGET_VERSION
