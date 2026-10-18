"""Small local worker used by the development application.

The production deployment can replace this with the bank's existing queue
and worker platform; application code only depends on the submit contract.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor


class BacktestWorker:
    """Run backtests outside the HTTP request thread."""

    def __init__(self, max_workers: int = 2) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="riskflow-backtest",
        )
        self._futures: dict[str, Future] = {}

    def submit(self, run_id: str, task: Callable[[], None]) -> None:
        """Submit a run task with a simple in-process handle."""
        self._futures[run_id] = self._executor.submit(task)

    def wait(self, run_id: str, timeout: float | None = None) -> None:
        """Wait for a local run, useful in integration tests and CLI."""
        future = self._futures.get(run_id)
        if future is not None:
            future.result(timeout=timeout)

    def shutdown(self) -> None:
        """Stop accepting new work."""
        self._executor.shutdown(wait=False, cancel_futures=True)
