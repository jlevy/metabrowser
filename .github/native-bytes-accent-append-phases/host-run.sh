#!/bin/bash
set -euo pipefail
test "$GITHUB_ACTIONS" = true
test "$RUNNER_ENVIRONMENT" = github-hosted
test "$RUNNER_OS" = macOS
case_name="${1:?fixed fixture shard required}"
test "$case_name" = binary-accent-8mib
protocol="$GITHUB_WORKSPACE/.github/native-bytes-accent-append-phases"
root="$RUNNER_TEMP/native-bytes-accent-append-phases"
evidence="$GITHUB_WORKSPACE/native-bytes-accent-append-phases-evidence"
mkdir -m 700 "$root"
mkdir -p "$root"/{tmp,uv,cargo,swift,npm,evidence} "$evidence"
export NATIVE_FINAL="$root" TMPDIR="$root/tmp" UV_CACHE_DIR="$root/uv" CARGO_TARGET_DIR="$root/cargo" npm_config_cache="$root/npm" UV_PYTHON=3.13.14
display_pid=''
finish() {
  code=$?
  trap - EXIT
  set +e
  display_code=0
  if [[ -n "$display_pid" ]]; then
    kill "$display_pid" 2>/dev/null || true
    for i in $(seq 1 50); do if ! kill -0 "$display_pid" 2>/dev/null; then break; fi; sleep 0.1; done
    if kill -0 "$display_pid" 2>/dev/null; then kill -KILL "$display_pid" 2>/dev/null || display_code=2; fi
    wait "$display_pid" 2>/dev/null || true
    if kill -0 "$display_pid" 2>/dev/null; then display_code=2; fi
  fi
  if [[ -d "$root/evidence" ]]; then cp -R "$root/evidence/." "$evidence/" || code=2; fi
  if [[ -d "$RUNNER_TEMP/native-chrome-pin/evidence" ]]; then mkdir -p "$evidence/chrome-pin"; cp -R "$RUNNER_TEMP/native-chrome-pin/evidence/." "$evidence/chrome-pin/" || code=2; fi
  bash "$GITHUB_WORKSPACE/.github/native-chrome-pin/pin.sh" detach
  detach_code=$?
  node "$protocol/finalize.mjs" "$evidence" "$code" "$detach_code" "$display_code"
  code=$?
  exit "$code"
}
trap finish EXIT
node "$protocol/verify.mjs"
pins="$GITHUB_WORKSPACE/.github/native-final/product-pins.json"
cp "$pins" "$GITHUB_WORKSPACE/.github/native-final/approved-host.json" "$root/evidence/"
for role in native cli; do
  sha=$(jq -er ".${role}_commit" "$pins")
  tree=$(jq -er ".${role}_tree" "$pins")
  test "$(git rev-parse "$sha^{tree}")" = "$tree"
  git worktree add --detach "$root/$role" "$sha"
  git -C "$root/$role" ls-tree -r HEAD > "$root/evidence/$role-tree.txt"
done
# Authenticate the exact producer, artifact, wheel, source, dependencies and
# pristine installed package through the unchanged qualification helper.
bash "$GITHUB_WORKSPACE/.github/native-final/wheel.sh"
unset GH_TOKEN GITHUB_TOKEN
export FINAL_METAB="$root/wheel-env/bin/metab"
node --test "$GITHUB_WORKSPACE/.github/native-chrome-pin/identity.test.mjs"
bash "$GITHUB_WORKSPACE/.github/native-chrome-pin/pin.sh" start
export CHROME_BIN="$RUNNER_TEMP/native-chrome-pin/mount/Google Chrome.app/Contents/MacOS/Google Chrome"
node --input-type=module - "$protocol" "$RUNNER_TEMP/native-chrome-pin/evidence" <<'CHROME'
import assert from 'node:assert/strict';import fs from 'node:fs';import path from 'node:path';
const [protocol,evidence]=process.argv.slice(2),approved=JSON.parse(fs.readFileSync(path.join(protocol,'../native-final/approved-host.json')));
const files=JSON.parse(fs.readFileSync(path.join(evidence,'start-files.json'))),runtime=JSON.parse(fs.readFileSync(path.join(evidence,'start-runtime.json')));
assert.deepEqual(files.content,approved.chrome);assert.equal(files.verification.strict,true);assert.deepEqual(runtime,approved.runtime);
CHROME
export BINARY_INPUTS="$root/native"
node --test "$protocol/contract.test.mjs" "$protocol/chrome-capture.test.mjs"
node "$protocol/installed-overlay.mjs" "$root/native" "$root/wheel-env" "$root/evidence/installed-wheel.json" "$root/evidence/installed-overlay.json"
uv run --no-project --offline --python "$root/wheel-env/bin/python" python -I "$protocol/module-stamp.py" "$root/evidence/installed-overlay.json" > "$root/evidence/module-stamp.json"
node "$protocol/overlays.cjs" "$root/native" "$root/native/bytes-accent-append-overlay.json"
cp "$root/native/bytes-accent-append-overlay.json" "$root/evidence/"
cd "$root/native"
swift build --package-path apps/macos --scratch-path "$root/swift" -c release --product WebKitDriver > "$root/evidence/build.log" 2>&1
bin=$(swift build --package-path apps/macos --scratch-path "$root/swift" -c release --show-bin-path)
shasum -a 256 "$bin/WebKitDriver" > "$root/evidence/driver.sha256"
swiftc -module-cache-path "$root/swift/module-cache" "$protocol/HoldDisplay.swift" -o "$root/hold-display"
"$root/hold-display" "$root/evidence/display-admission.json" > "$root/evidence/display.log" 2>&1 &
display_pid=$!
for i in $(seq 1 40); do
  if test -s "$root/evidence/display-admission.json"; then break; fi
  kill -0 "$display_pid"
  sleep 0.25
done
test -s "$root/evidence/display-admission.json"
swift -module-cache-path "$root/swift/module-cache" -e 'import Foundation; print(ProcessInfo.processInfo.isLowPowerModeEnabled)' > "$root/evidence/low-power.txt"
test "$(cat "$root/evidence/low-power.txt")" = false
node - "$root/evidence/display-admission.json" <<'DISPLAY'
const fs=require('node:fs'),assert=require('node:assert/strict');const d=JSON.parse(fs.readFileSync(process.argv[2]));
assert.equal(d.width,1600);assert.equal(d.height,1200);assert.equal(d.scale,1);assert.equal(d.refreshHz,60);assert(d.visibleWidth>=1200&&d.visibleHeight>=842);
DISPLAY
export UV_OFFLINE=1 UV_NO_SYNC=1
node "$protocol/campaign.mjs" "$root/native" "$evidence/campaign" "$bin/WebKitDriver" "$case_name" > "$root/evidence/campaign.log" 2>&1
