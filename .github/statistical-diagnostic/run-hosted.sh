#!/usr/bin/env bash
set -euo pipefail
support="$RUNNER_TEMP/mb-statistical"
diag="$GITHUB_WORKSPACE/.github/statistical-diagnostic"
export TMPDIR="$support/tmp" UV_CACHE_DIR="$support/uv" CARGO_TARGET_DIR="$support/cargo/held"
export UV_PYTHON=3.13.14 PYTHONDONTWRITEBYTECODE=1
unset PYTHONPATH METABROWSER_REQUEST_LOG GH_TOKEN GITHUB_TOKEN
node "$diag/campaign.cjs" --support "$support" --output "$support/evidence/campaign" \
  --chrome "$(cat "$support/chrome/browser.path")" --shard "$SHARD_ID"
