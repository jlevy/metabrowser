#!/bin/bash
set -euo pipefail
umask 077
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "${RUNNER_OS:-}" = macOS
test "$(uname -sm)" = 'Darwin arm64'
protocol="$GITHUB_WORKSPACE/.github/native-chrome-ax-discovery"
pin="$GITHUB_WORKSPACE/.github/native-chrome-pin/pin.sh"
root="$RUNNER_TEMP/native-chrome-ax-discovery"
evidence="$GITHUB_WORKSPACE/native-chrome-ax-discovery-evidence"
mkdir -m 700 "$root"
mkdir -p "$root"/{tmp,uv,cargo,npm,swift} "$evidence"
export TMPDIR="$root/tmp" UV_CACHE_DIR="$root/uv" CARGO_TARGET_DIR="$root/cargo" npm_config_cache="$root/npm"
display_pid=''
snapshot_ready=false
finish() {
  code=$?
  trap - EXIT
  set +e
  end_code=0
  if [[ "$snapshot_ready" == true ]]; then bash "$pin" end > "$evidence/pin-end.log" 2>&1; end_code=$?; fi
  if [[ "$end_code" != 0 ]]; then code=2; fi
  bash "$pin" detach > "$evidence/pin-detach.log" 2>&1
  detach_code=$?
  if [[ "$detach_code" != 0 ]]; then code=2; fi
  if [[ -n "$display_pid" ]]; then kill "$display_pid" 2>/dev/null; wait "$display_pid" 2>/dev/null; fi
  node -e 'require("fs").writeFileSync(process.argv[1],JSON.stringify({exit_code:Number(process.argv[2]),snapshot_ready:process.argv[3]==="true",end_code:Number(process.argv[4]),detach_code:Number(process.argv[5])})+"\n")' "$evidence/host-finalization.json" "$code" "$snapshot_ready" "$end_code" "$detach_code"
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
node --test "$protocol/contract.test.mjs" "$GITHUB_WORKSPACE/.github/native-chrome-pin/identity.test.mjs" > "$evidence/mock-tests.log" 2>&1
swiftc -parse-as-library -module-cache-path "$root/swift/module-cache" "$protocol/ChromeAX.swift" -o "$root/chrome-ax" > "$evidence/build.log" 2>&1
shasum -a 256 "$root/chrome-ax" > "$evidence/driver.sha256"
"$root/chrome-ax" preflight > "$evidence/ax-preflight.json" 2> "$evidence/ax-preflight.stderr"
node -e 'const r=JSON.parse(require("fs").readFileSync(process.argv[1]));if(r.status!=="eligible"||r.trusted!==true||r.prompt_requested!==false||r.tcc_changed!==false)throw Error(r.reason);' "$evidence/ax-preflight.json"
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
const fs=require('node:fs'),assert=require('node:assert/strict'),d=JSON.parse(fs.readFileSync(process.argv[2]));
assert.equal(d.width,1600);assert.equal(d.height,1200);assert.equal(d.scale,1);assert.equal(d.refreshHz,60);assert(d.visibleWidth>=1200&&d.visibleHeight>=842);
DISPLAY
bash "$pin" start > "$evidence/pin-start.log" 2>&1
snapshot_ready=true
export CHROME_BIN="$RUNNER_TEMP/native-chrome-pin/mount/Google Chrome.app/Contents/MacOS/Google Chrome"
node - "$protocol/approved-host.json" "$RUNNER_TEMP/native-chrome-pin/evidence" <<'PIN'
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),approved=JSON.parse(fs.readFileSync(process.argv[2])),root=process.argv[3];
const files=JSON.parse(fs.readFileSync(path.join(root,'start-files.json'))),runtime=JSON.parse(fs.readFileSync(path.join(root,'start-runtime.json')));
assert.deepEqual(files.content,approved.chrome);assert.equal(files.verification.strict,true);assert.deepEqual(runtime,approved.runtime);
PIN
node "$protocol/run.mjs" "$root/chrome-ax" "$evidence" > "$evidence/pilot.log" 2>&1
