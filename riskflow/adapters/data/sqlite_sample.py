"""SQLite sample adapter used by the local workbench."""

from riskflow.application.sample_service import SampleService


class SqliteSampleService(SampleService):
    """Named adapter so the application service stays storage-agnostic."""
