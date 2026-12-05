#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
bundle="$(cd "$(dirname "$0")" && pwd)"
candidate="$(cd "${1:?candidate checkout}" && pwd)"
host="${2:?fixed host slot}"
evidence="${3:?new evidence directory}"
test ! -e "$evidence"
mkdir -p "$evidence"
cp "$bundle/config.json" "$bundle/schedule.json" "$evidence/"
node "$bundle/overlays.cjs" "$candidate" "$candidate/binary-layout-overlay.json"
cp "$candidate/binary-layout-overlay.json" "$evidence/"
cd "$candidate"
# Installation and compilation precede the bounded campaign quiet admission.
make install
NODE_PATH="$candidate/node_modules" node --test "$bundle/smoke.test.cjs"
swift build --package-path apps/macos --scratch-path "$TMPDIR/binary-layout-swift" -c release --product WebKitDriver
driver="$(swift build --package-path apps/macos --scratch-path "$TMPDIR/binary-layout-swift" -c release --show-bin-path)/WebKitDriver"
shasum -a 256 "$driver" > "$evidence/driver.sha256"
swiftc "$bundle/HoldDisplay.swift" -o "$TMPDIR/binary-layout-display"
"$TMPDIR/binary-layout-display" "$evidence/display-admission.json" > "$evidence/display.log" 2>&1 &
display_pid=$!
cleanup_display() {
  if jobs -pr | grep -qx "$display_pid"; then kill -TERM "$display_pid"; fi
  wait "$display_pid" 2>/dev/null || true
}
trap cleanup_display EXIT
for attempt in $(seq 1 40); do
  if test -s "$evidence/display-admission.json"; then break; fi
  kill -0 "$display_pid"
  sleep 0.25
done
test -s "$evidence/display-admission.json"
node -e 'const fs=require("fs"),assert=require("assert/strict"),d=JSON.parse(fs.readFileSync(process.argv[1]));assert.equal(d.width,1600);assert.equal(d.height,1200);assert.equal(d.refreshHz,60);assert.equal(d.scale,1);assert(d.visibleWidth>=1200&&d.visibleHeight>=842)' "$evidence/display-admission.json"
unset GH_TOKEN GITHUB_TOKEN METABROWSER_REQUEST_LOG
node "$bundle/campaign.mjs" --root "$candidate" --out "$evidence/campaign" --host "$host" --driver "$driver" --metab "$candidate/.venv/bin/metab"
