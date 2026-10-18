"""Launch the local RiskFlow workbench.

Run from the repository root:
    conda run -n risk python scripts/run_web.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import uvicorn

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# The repository itself is the riskflow package root. Add its parent so the
# package can be imported without relying on an editable-install artifact.
sys.path.insert(0, str(PROJECT_ROOT.parent))


if __name__ == "__main__":
    uvicorn.run(
        "riskflow.interfaces.api.main:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )
