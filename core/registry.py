"""Experiment registry: append-only CSV + JSON log of backtest runs (stdlib only)."""

from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path

import pandas as pd


class RunRegistry:
    """File-backed registry keyed by run_id with fingerprint search."""

    def __init__(self, path: str | Path) -> None:
        self.root = Path(path)
        self.root.mkdir(parents=True, exist_ok=True)

    def log(self, frame: pd.DataFrame, meta: dict | None = None) -> Path:
        """Persist one run frame plus metadata; return the frame path."""
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        digest = hashlib.sha256(
            pd.util.hash_pandas_object(frame, index=True).to_numpy().tobytes()
        ).hexdigest()[:12]
        run_id = f"{stamp}_{digest}"
        target = self.root / f"{run_id}.csv"
        frame.to_csv(target, index=False)
        sidecar = {
            "run_id": run_id,
            "time": stamp,
            "rows": len(frame),
            "fingerprint": str(frame["fingerprint"].iloc[0]) if "fingerprint" in frame else "",
            "strategy": str(frame["strategy"].iloc[0]) if "strategy" in frame else "",
            "version": str(frame["version"].iloc[0]) if "version" in frame else "",
            "meta": dict(meta or {}),
        }
        (self.root / f"{run_id}.json").write_text(
            json.dumps(sidecar, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
        return target

    def list_runs(self) -> pd.DataFrame:
        """List every logged run from its sidecar metadata."""
        rows = []
        for sidecar in sorted(self.root.glob("*.json")):
            try:
                rows.append(json.loads(sidecar.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                continue
        frame = pd.DataFrame(
            rows, columns=["run_id", "time", "rows", "fingerprint", "strategy", "version", "meta"]
        )
        return frame.sort_values("time").reset_index(drop=True)

    def load(self, run_id: str) -> pd.DataFrame:
        """Reload one run frame by id."""
        target = self.root / f"{run_id}.csv"
        if not target.exists():
            raise ValueError(f"Unknown run_id {run_id!r} in {self.root}.")
        return pd.read_csv(target)
