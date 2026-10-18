"""SQLite application-store adapter."""

from riskflow.application.store import AppStore


class SqliteAppStore(AppStore):
    """Named adapter for local SQLite persistence."""
