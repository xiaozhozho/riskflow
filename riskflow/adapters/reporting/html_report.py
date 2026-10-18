"""HTML report adapter."""

from riskflow.application.report_service import build_report_html


def render_html_report(run: dict) -> str:
    """Render a deterministic HTML report through the local adapter."""
    return build_report_html(run)
