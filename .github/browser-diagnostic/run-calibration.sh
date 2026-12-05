#!/usr/bin/env bash
set -euo pipefail

scratch="$RUNNER_TEMP/mb-calibrate-post-move"
diag="$GITHUB_WORKSPACE/.github/browser-diagnostic"
mkdir -p "$scratch"/{tmp,uv,cargo,evidence/prepared}
export TMPDIR="$scratch/tmp" UV_CACHE_DIR="$scratch/uv" CARGO_TARGET_DIR="$scratch/cargo"
export PYTHONDONTWRITEBYTECODE=1
cp -R "$diag/." "$scratch/evidence/prepared/"
cp .github/workflows/cli-0170-browser-diagnostic.yml "$scratch/evidence/prepared/"
node "$diag/calibration/smoke.cjs"
cp "$diag/calibration/smoke.json" "$scratch/evidence/prepared/calibration/"
bash "$diag/install-chrome.sh" "$scratch/chrome" "$scratch/evidence"
uv python install 3.13.14
interpreter=$(uv python find --managed-python 3.13.14)
node "$diag/calibration/run.cjs" --chrome "$(cat "$scratch/chrome/browser.path")" \
  --python "$interpreter" --output "$scratch/evidence/calibration"
