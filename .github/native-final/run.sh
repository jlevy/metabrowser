#!/bin/bash
set -euo pipefail
[[ "$GITHUB_ACTIONS" == true && "$RUNNER_ENVIRONMENT" == github-hosted && $(uname -sm) == 'Darwin arm64' ]]
support="$GITHUB_WORKSPACE/.github/native-final"
evidence="$NATIVE_FINAL/evidence"
cd "$NATIVE_TREE_DIR"
swiftc "$support/HoldDisplay.swift" -o "$TMPDIR/hold-review-display"
"$TMPDIR/hold-review-display" "$evidence/display-admission.json" > "$evidence/display.log" 2>&1 &
display_pid=$!
cleanup_display() {
  kill "$display_pid" 2>/dev/null || true
  wait "$display_pid" 2>/dev/null || true
}
trap cleanup_display EXIT
for i in $(seq 1 40); do
  if test -s "$evidence/display-admission.json"; then break; fi
  kill -0 "$display_pid" || { cat "$evidence/display.log"; exit 1; }
  sleep 0.25
done
test -s "$evidence/display-admission.json"
node "$support/admit-load.mjs" "$evidence/load-admission.jsonl"
kill -0 "$display_pid"
node "$support/run-full.mjs"
kill -0 "$display_pid"
