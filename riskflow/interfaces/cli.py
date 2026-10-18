"""Command-line interface for local validation, backtesting, and reports."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from riskflow.application.backtest_service import BacktestService
from riskflow.application.report_service import build_report_html
from riskflow.application.sample_service import SampleService
from riskflow.application.store import AppStore
from riskflow.worker import BacktestWorker

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-db", default=str(PROJECT_ROOT / "data" / "riskflow_app.db"))
    parser.add_argument("--sample-db", default=str(PROJECT_ROOT / "data" / "risk_test_wide.db"))
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate")
    validate.add_argument("--draft-id", default="draft_baseline")

    backtest = subparsers.add_parser("backtest")
    backtest.add_argument("--draft-id", default="draft_baseline")
    backtest.add_argument("--split", choices=["all", "train", "valid", "oot"], default="all")
    backtest.add_argument(
        "--manual-resolution", choices=["separate", "approve", "reject"], default="separate"
    )
    backtest.add_argument("--report", type=Path)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute one CLI command."""
    args = _build_parser().parse_args(argv)
    store = AppStore(args.app_db)
    samples = SampleService(args.sample_db)
    worker = BacktestWorker(max_workers=1)
    service = BacktestService(store, samples, worker)
    try:
        draft = store.get_draft(args.draft_id)
        if args.command == "validate":
            from riskflow.engine.compiler import compile_policy

            plan = compile_policy(draft.spec, [item["name"] for item in samples.fields()])
            print(
                json.dumps(
                    {
                        "valid": plan.valid,
                        "issues": [item.to_dict() for item in plan.issues],
                        "warnings": [item.to_dict() for item in plan.warnings],
                        "execution_plan": plan.execution_plan(),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0 if plan.valid else 1

        run = service.run_sync(
            draft.id,
            draft.revision,
            "risk_test_wide",
            {
                "split": args.split,
                "manual_resolution": args.manual_resolution,
            },
        )
        if run["status"] != "COMPLETED":
            print(run.get("error") or "Backtest failed", file=sys.stderr)
            return 1
        print(json.dumps(run["result"]["summary"], ensure_ascii=False, indent=2))
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(build_report_html(run), encoding="utf-8")
            print(f"report: {args.report}")
        return 0
    finally:
        worker.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
