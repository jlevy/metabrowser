#!/usr/bin/env bash
set -euo pipefail
support="$RUNNER_TEMP/mb-browser-timing"
diag="$GITHUB_WORKSPACE/.github/browser-diagnostic"
export TMPDIR="$support/tmp" UV_CACHE_DIR="$support/uv" CARGO_TARGET_DIR="$support/cargo"
export PYTHONDONTWRITEBYTECODE=1
# Native timing capability receipt from run 47443168435, artifact 15897159414.
export EXPECTED_CHROME_REVISION='@0cefb18236a23db1ebb6b2bc040fbbaf8cbe759e'
node "$diag/smoke.cjs"
node "$diag/smoke_campaign.cjs"
uv run --no-project --offline --python "$support/candidate-env/bin/python" python "$diag/smoke_replay.py"
uv run --no-project --offline --python "$support/candidate-env/bin/python" python "$diag/smoke_empty_observer.py"
node "$diag/campaign.cjs" --support "$support" --output "$support/evidence/browser-hypotheses" --chrome "$(cat "$support/chrome/browser.path")"
