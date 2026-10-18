#!/usr/bin/env bash
set -euo pipefail

root_dir=$(cd "$(dirname "$0")/.." && pwd)
frontend_dir=${RISKFLOW_FRONTEND_DIR:-"$root_dir/../cash-analysis-agent/my-app"}
mode=${1:-write}

if [[ "$mode" != "write" && "$mode" != "check" ]]; then
  echo "usage: $0 [write|check]" >&2
  exit 2
fi

cd "$root_dir"

if [[ "$mode" == "write" ]]; then
  conda run -n risk ruff check --fix riskflow tests scripts examples
  conda run -n risk black riskflow tests scripts examples
  (cd "$frontend_dir" && npm run format)
  (cd "$root_dir/web" && npm run format)
else
  conda run -n risk ruff check riskflow tests scripts examples
  conda run -n risk black --check riskflow tests scripts examples
  (cd "$frontend_dir" && npm run format:check)
  (cd "$root_dir/web" && npm run format:check)
fi
