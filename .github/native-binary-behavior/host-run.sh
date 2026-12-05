#!/bin/bash
set -euo pipefail
umask 077
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "${RUNNER_OS:-}" = macOS
test "$(uname -sm)" = 'Darwin arm64'
protocol="$GITHUB_WORKSPACE/.github/native-binary-behavior"
root="$RUNNER_TEMP/native-binary-behavior"
evidence="$GITHUB_WORKSPACE/native-binary-behavior-evidence"
mkdir -m 700 "$root"
mkdir -p "$root"/{tmp,uv,cargo,npm,swift} "$evidence"
export TMPDIR="$root/tmp" UV_CACHE_DIR="$root/uv" CARGO_TARGET_DIR="$root/cargo" npm_config_cache="$root/npm"
display_pid=''
finish() {
  code=$?
  trap - EXIT
  set +e
  if [[ -n "$display_pid" ]]; then kill "$display_pid" 2>/dev/null; wait "$display_pid" 2>/dev/null; fi
  node -e 'require("fs").writeFileSync(process.argv[1],JSON.stringify({exit_code:Number(process.argv[2])})+"\n")' "$evidence/host-finalization.json" "$code"
  exit "$code"
}
trap finish EXIT
unset GH_TOKEN GITHUB_TOKEN
node "$protocol/verify.mjs"
test "$(node --version)" = v24.18.0
test "$(sw_vers -productVersion)" = 26.7.2
test "$(sw_vers -buildVersion)" = 25G332
xcodebuild -version > "$evidence/xcode.txt"
test "$(cat "$evidence/xcode.txt")" = $'Xcode 26.6\nBuild version 17F113'
swiftc --version > "$evidence/swift.txt"
node --test "$protocol/contract.test.mjs" > "$evidence/mock-tests.log" 2>&1
swiftc -parse-as-library -module-cache-path "$root/swift/module-cache" \
  "$protocol/BehaviorDriver.swift" "$protocol/PageFind.swift" "$protocol/ForegroundExperiment.swift" \
  -o "$root/behavior-driver" > "$evidence/build.log" 2>&1
shasum -a 256 "$root/behavior-driver" > "$evidence/driver.sha256"
swiftc -module-cache-path "$root/swift/module-cache" "$protocol/HoldDisplay.swift" -o "$root/hold-display" >> "$evidence/build.log" 2>&1
"$root/hold-display" "$evidence/display-admission.json" > "$evidence/display.log" 2>&1 &
display_pid=$!
for i in $(seq 1 40); do
  if test -s "$evidence/display-admission.json"; then break; fi
  kill -0 "$display_pid"
  sleep 0.25
done
test -s "$evidence/display-admission.json"
node - "$evidence/display-admission.json" <<'DISPLAY'
const fs=require('node:fs'),assert=require('node:assert/strict');const d=JSON.parse(fs.readFileSync(process.argv[2]));
assert.equal(d.width,1600);assert.equal(d.height,1200);assert.equal(d.scale,1);assert.equal(d.refreshHz,60);assert(d.visibleWidth>=1200&&d.visibleHeight>=842);
DISPLAY
export MB_NATIVE_FOREGROUND_EXPERIMENT=native-binary-behavior-001
export MB_NATIVE_FOREGROUND_CONDITION=confirmed
export MB_NATIVE_FOREGROUND_SLOT=behavior-webkit
node "$protocol/run.mjs" "$root/behavior-driver" "$evidence" > "$evidence/pilot.log" 2>&1
