#!/usr/bin/env bash
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" = true && "${RUNNER_ENVIRONMENT:-}" = github-hosted ]] || { echo 'Hosted-only rehearsal; local app launch refused' >&2; exit 2; }
test "$#" = 3
candidate=$(cd "$1" && pwd -P)
app=$(cd "$2" && pwd -P)
evidence=$(mkdir -p "$3" && cd "$3" && pwd -P)
diag=$(cd "$(dirname "$0")" && pwd -P)
test "$(uname -m)" = arm64
test "$(git -C "$candidate" rev-parse HEAD)" = a9685d185fa591f4a9011fcf1ff633c82c01df51
test "$(git -C "$candidate" rev-parse HEAD^{tree})" = 13b413e39f0e33c936917b74e1c06b0aa8369607
test -z "$(git -C "$candidate" status --porcelain)"
metab="$candidate/.venv/bin/metab"
test -x "$metab"
test "$("$metab" --version)" = 'metab 0.17.0.dev335+a9685d1 (+111 commits, a9685d1)'
printf '%s  %s\n' bb1f051a03991e09694db327020404e063a68edad481eaa0874cd1defef8bd4e "$app/Contents/MacOS/Metabrowser" | shasum -a 256 --check
test "$(plutil -extract MetabrowserSourceCommit raw -o - "$app/Contents/Info.plist")" = a9685d185fa591f4a9011fcf1ff633c82c01df51
test "$(plutil -extract MetabrowserBuildVariant raw -o - "$app/Contents/Info.plist")" = release
codesign --verify --deep --strict --verbose=2 "$app" > "$evidence/signature-verification.txt" 2>&1
codesign -dv --verbose=4 "$app" > "$evidence/signature.txt" 2>&1
grep -q '^Signature=adhoc$' "$evidence/signature.txt"
! grep -q '^Authority=' "$evidence/signature.txt"
unset GH_TOKEN GITHUB_TOKEN PYTHONPATH PYTHONHOME
work="$RUNNER_TEMP/native-lifecycle/runtime"
test ! -e "$work"
mkdir -p "$work"
"$metab" --version > "$evidence/runtime-version.txt"
cp "$app/Contents/Info.plist" "$evidence/app-info.plist"
shasum -a 256 "$candidate/uv.lock" "$candidate/package-lock.json" "$app/Contents/MacOS/Metabrowser" > "$evidence/runtime-inputs.sha256"
xcrun swiftc -module-cache-path "$RUNNER_TEMP/native-lifecycle/swift-module-cache" "$diag/Lifecycle.swift" -o "$work/Lifecycle"
"$work/Lifecycle" --self-test > "$evidence/parser-smoke.txt" 2>&1
# BEGIN SUPPLEMENTARY LOG COLLECTOR
start_log() {
  log_executable=$1
  "$log_executable" stream --style ndjson --level debug --predicate 'subsystem == "io.github.jlevy.metabrowser"' > "$evidence/unified-app-log.jsonl" 2> "$evidence/unified-app-log.stderr" &
  log_pid=$!
  log_identity=$(ps -p "$log_pid" -o lstart=,command= 2>/dev/null || true)
  if [[ "$log_identity" != *" $log_executable stream "* ]]; then log_identity=; fi
  printf '%s\n' "$log_pid" > "$evidence/unified-app-log-pid.txt"
  printf '%s\n' "$log_identity" > "$evidence/unified-app-log-identity.txt"
  sleep 1
  if [[ -n "$log_identity" ]] && kill -0 "$log_pid" 2>/dev/null; then
    printf '%s\n' '{"available_at_start":true}' > "$evidence/unified-app-log-capability.json"
  else
    printf '%s\n' '{"available_at_start":false,"reason":"collector exited or identity unavailable; core lifecycle continues"}' > "$evidence/unified-app-log-capability.json"
  fi
}
stop_log() {
  # Compare this child's recorded start/command identity before signaling its PID.
  current_log_identity=$(ps -p "$log_pid" -o lstart=,command= 2>/dev/null || true)
  if [[ -n "${log_identity:-}" && "$current_log_identity" = "$log_identity" ]]; then
    kill -TERM "$log_pid" 2>/dev/null || true
  fi
  for check in {1..30}; do
    if ! kill -0 "$log_pid" 2>/dev/null; then break; fi
    sleep 0.1
  done
  if kill -0 "$log_pid" 2>/dev/null; then
    printf '%s\n' 'unavailable: collector exit not observed; no additional signal authorized' > "$evidence/unified-app-log-exit.txt"
    return 0
  fi
  if wait "$log_pid" 2>/dev/null; then log_exit=0; else log_exit=$?; fi
  printf '%s\n' "$log_exit" > "$evidence/unified-app-log-exit.txt"
}
# END SUPPLEMENTARY LOG COLLECTOR
start_log /usr/bin/log
trap stop_log EXIT
set +e
"$work/Lifecycle" "$app" "$metab" "$work" "$evidence" > "$evidence/controller.stdout" 2> "$evidence/controller.stderr"
result=$?
set -e
printf '%s\n' "$result" > "$evidence/controller-exit.txt"
# Owned runtime evidence is retained even if the controller refuses. No cache or app
# state is erased to make a later attempt pass. No replacement attempt is scheduled.
if [[ -d "$work/state" ]]; then ditto "$work/state" "$evidence/event-state"; fi
exit "$result"
