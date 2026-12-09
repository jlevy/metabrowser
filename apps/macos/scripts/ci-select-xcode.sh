#!/usr/bin/env bash
# Selects the pinned Xcode on a macOS GitHub Actions runner and confirms its version.
set -euo pipefail
xcode="${XCODE:?XCODE must be set (e.g. 26.6)}"
sudo xcode-select --switch "/Applications/Xcode_${xcode}.app"
sw_vers
xcodebuild -version
swift --version
test "$(xcodebuild -version | head -n 1)" = "Xcode ${xcode}"
