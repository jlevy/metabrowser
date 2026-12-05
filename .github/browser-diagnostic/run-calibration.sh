#!/usr/bin/env bash
set -euo pipefail

scratch="$RUNNER_TEMP/mb-calibrate-begin-frame"
diag="$GITHUB_WORKSPACE/.github/browser-diagnostic"
mkdir -p "$scratch"/{tmp,uv,cargo,evidence/prepared}
export TMPDIR="$scratch/tmp" UV_CACHE_DIR="$scratch/uv" CARGO_TARGET_DIR="$scratch/cargo"
export PYTHONDONTWRITEBYTECODE=1
cp -R "$diag/." "$scratch/evidence/prepared/"
cp .github/workflows/cli-0170-browser-diagnostic.yml "$scratch/evidence/prepared/"
node "$diag/prepare.cjs"
node "$diag/smoke.cjs"
cp "$diag/smoke.json" "$scratch/evidence/prepared/"
cp "$diag/calibration/"{run.cjs,dependencies.json} "$scratch/evidence/prepared/calibration/"
cp "$diag/prepared/frame-trace-hook.cjs" "$scratch/evidence/prepared/prepared/"
bash "$diag/install-chrome.sh" "$scratch/chrome" "$scratch/evidence"
uv python install 3.13.14
interpreter=$(uv python find --managed-python 3.13.14)
node "$diag/calibration/run.cjs" --chrome "$(cat "$scratch/chrome/browser.path")" \
  --python "$interpreter" --output "$scratch/evidence/calibration"
