#!/usr/bin/env bash
set -euo pipefail

support="$RUNNER_TEMP/mb-browser-timing"
diag="$GITHUB_WORKSPACE/.github/browser-diagnostic"
evidence="$support/evidence"
mkdir -p "$support"/{tmp,uv,cargo,evidence,chrome}
export TMPDIR="$support/tmp" UV_CACHE_DIR="$support/uv" CARGO_TARGET_DIR="$support/cargo"
export PYTHONDONTWRITEBYTECODE=1

bash "$diag/install-chrome.sh" "$support/chrome" "$evidence"
chrome="$(cat "$support/chrome/browser.path")"
node "$diag/prepare.cjs"
node "$diag/smoke.cjs"
uv run --no-project --offline --python 3.13.14 python "$diag/smoke_replay.py"
cp "$diag/prepared.json" "$diag/inputs.json" "$evidence/"
xvfb-run -a -s '-screen 0 1920x1200x24' node "$diag/capability.cjs" "$chrome" "$evidence/capability.json"
uv run --no-project --offline --python 3.13.14 python "$diag/replay_receipts.py" "$evidence/capability"
node "$diag/capability-check.cjs" "$evidence/capability"
