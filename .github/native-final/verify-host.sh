#!/bin/bash
set -euo pipefail
phase="${1:?expected start or end}"
[[ "$phase" == start || "$phase" == end ]]
evidence="$NATIVE_FINAL/evidence"
approved="$evidence/approved-host.json"
snapshot="$RUNNER_TEMP/native-chrome-pin/evidence"
jq -e --slurpfile h "$approved" '.content==$h[0].chrome and .verification.strict==true' "$snapshot/$phase-files.json" > /dev/null
jq -e --slurpfile h "$approved" '.==$h[0].runtime' "$snapshot/$phase-runtime.json" > /dev/null
test "$(xcodebuild -version)" = "$(jq -r .xcode "$approved")"
test "$(sw_vers -productVersion) ($(sw_vers -buildVersion))" = "$(jq -r .macos "$approved")"
test "$(defaults read /System/Library/Frameworks/WebKit.framework/Resources/Info CFBundleVersion)" = "$(jq -r .webkit "$approved")"
test "$(node --version)" = v24.18.0
compiler_hash=$(jq -er .swift_sha256 "$approved")
for compiler in swiftc swift-frontend; do
  file=$(xcrun --find "$compiler")
  printf '%s  %s\n' "$compiler_hash" "$file" | shasum -a 256 -c -
done
{
  sw_vers
  uname -m
  node --version
  uv --version
  xcodebuild -version
  xcrun swiftc --version
  shasum -a 256 "$(xcrun --find swiftc)" "$(xcrun --find swift-frontend)" "$(command -v node)"
  printf 'ImageOS=%s ImageVersion=%s\n' "$ImageOS" "$ImageVersion"
} > "$evidence/$phase-toolchain.txt"
