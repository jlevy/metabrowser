#!/usr/bin/env bash
set -euo pipefail

support="$RUNNER_TEMP/mb-active-attribution"
export TMPDIR="$support/tmp" UV_CACHE_DIR="$support/uv" CARGO_TARGET_DIR="$support/cargo"
export PYTHONOPTIMIZE=0
uv run --no-project --offline --python "$support/candidate-env/bin/python" python \
  .github/phase-attribution/active/run.py \
  --support "$support" --output "$support/evidence/active" |
  tee "$support/evidence/summary.jsonl"
