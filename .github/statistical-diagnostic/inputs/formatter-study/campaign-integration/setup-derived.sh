#!/usr/bin/env bash
set -euo pipefail
support=${1:?repository-standard setup support directory}
study=${2:?verified formatter-study directory}
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test -f "$support/wheels.zip"
export TMPDIR="$support/tmp" UV_CACHE_DIR="$support/uv" CARGO_TARGET_DIR="$support/cargo/held"
export UV_PYTHON=3.13.14 PYTHONDONTWRITEBYTECODE=1
unset PYTHONPATH GH_TOKEN GITHUB_TOKEN
test ! -e "$support/formatter-derived"
node -e 'require(process.argv[1]).verifiedInputs()' "$study/campaign-integration/roster.cjs"
printf '%s  %s\n' d20f510bfb1d415f61a2a4b1780b9c20b8b635bbba06c90dbc1bfceec31e6dfb "$support/wheels.zip" | sha256sum -c -
original=$(cat "$support/held.wheel-path")
uv run --no-project --offline --python 3.13.14 python -IB "$study/prepare.py" "$original" "$support/formatter-derived"
cmp "$support/formatter-derived/variant-manifest.json" "$study/variant-manifest.json"
for role in A B; do
  wheel=$(jq -er --arg role "$role" '.roles[$role].wheel_name' "$study/variant-manifest.json")
  digest=$(jq -er --arg role "$role" '.roles[$role].wheel_sha256' "$study/variant-manifest.json")
  target="$support/formatter-derived/$role/$wheel"
  printf '%s  %s\n' "$digest" "$target" | sha256sum -c -
  (set -C; printf '%s\n' "$target" > "$support/$role.wheel-path")
done
