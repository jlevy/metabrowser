#!/bin/bash
set -euo pipefail
test "$GITHUB_ACTIONS" = true
test "$RUNNER_ENVIRONMENT" = github-hosted
test "$RUNNER_OS" = macOS
test -z "${GITHUB_TOKEN:-}"
test -z "${GH_TOKEN:-}"
protocol="$GITHUB_WORKSPACE/.github/native-binary-block-count"
root="$RUNNER_TEMP/native-binary-block-count"
evidence="$GITHUB_WORKSPACE/native-binary-block-count-evidence"
mkdir -m 700 "$root"
mkdir -p "$root"/{tmp,uv,cargo,swift} "$evidence"
export TMPDIR="$root/tmp" UV_CACHE_DIR="$root/uv" CARGO_TARGET_DIR="$root/cargo"
export UV_PYTHON=3.13.14
node "$protocol/verify.mjs"
base=$(node -p 'require(process.argv[1]).base' "$protocol/config.json")
git worktree add --detach "$root/candidate" "$base"
test -z "$(git -C "$root/candidate" status --porcelain)"
node "$protocol/overlays.cjs" "$root/candidate" "$root/candidate/binary-block-count-overlay.json"
cp "$root/candidate/binary-block-count-overlay.json" "$evidence/"
cp "$protocol/manifest.json" "$protocol/config.json" "$protocol/schedule.json" "$evidence/"
cd "$root/candidate"
uv python install 3.13.14
make install
swift build --package-path apps/macos --scratch-path "$root/swift" -c release --product WebKitDriver > "$evidence/build.log" 2>&1
bin=$(swift build --package-path apps/macos --scratch-path "$root/swift" -c release --show-bin-path)
shasum -a 256 "$bin/WebKitDriver" > "$evidence/driver.sha256"
swiftc "$protocol/HoldDisplay.swift" -o "$root/hold-display"
"$root/hold-display" "$evidence/display-admission.json" > "$evidence/display.log" 2>&1 &
display_pid=$!
cleanup_display() { kill "$display_pid" 2>/dev/null || true; wait "$display_pid" 2>/dev/null || true; }
trap cleanup_display EXIT
for i in $(seq 1 40); do
  if test -s "$evidence/display-admission.json"; then break; fi
  kill -0 "$display_pid"
  sleep 0.25
done
test -s "$evidence/display-admission.json"
swift -e 'import Foundation; print(ProcessInfo.processInfo.isLowPowerModeEnabled)' > "$evidence/low-power.txt"
test "$(cat "$evidence/low-power.txt")" = false
node - "$evidence/display-admission.json" <<'DISPLAY'
const fs=require('node:fs'),assert=require('node:assert/strict');const d=JSON.parse(fs.readFileSync(process.argv[2]));
assert.equal(d.width,1600);assert.equal(d.height,1200);assert.equal(d.scale,1);assert.equal(d.refreshHz,60);assert(d.visibleWidth>=1200&&d.visibleHeight>=842);
DISPLAY
export UV_OFFLINE=1 UV_NO_SYNC=1
node "$protocol/campaign.mjs" "$root/candidate" "$evidence/campaign" "$bin/WebKitDriver" > "$evidence/campaign.log" 2>&1
