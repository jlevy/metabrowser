#!/usr/bin/env bash
set -euo pipefail
support="$RUNNER_TEMP/mb-browser-timing"
diag="$GITHUB_WORKSPACE/.github/browser-diagnostic"
export TMPDIR="$support/tmp" UV_CACHE_DIR="$support/uv" CARGO_TARGET_DIR="$support/cargo"
export PYTHONDONTWRITEBYTECODE=1
# Authenticated capability receipt, run 47443168435 and artifact 15897159414.
export EXPECTED_CHROME_REVISION='@0cefb18236a23db1ebb6b2bc040fbbaf8cbe759e'
node "$diag/prepare.cjs"
(
  cd "$diag"
  sha256sum --check expected-generated.sha256
)
node "$diag/smoke.cjs"
node "$diag/smoke_campaign.cjs"
node "$diag/smoke-dephased.cjs"
for smoke in smoke_replay.py smoke_empty_observer.py smoke_corpus.py; do
  uv run --no-project --offline --python "$support/candidate-env/bin/python" python "$diag/$smoke"
done
cp "$diag/"{prepared.json,smoke.json,smoke-campaign.json,smoke-dephased.json,smoke-replay.json,smoke-corpus.json,smoke-corpus-filesystem.json} "$support/evidence/prepared/"
node "$diag/campaign.cjs" --support "$support" --output "$support/evidence/browser-cadence" --chrome "$(cat "$support/chrome/browser.path")"
