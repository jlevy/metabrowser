#!/bin/bash
set -euo pipefail
root="$RUNNER_TEMP/native-final"
evidence="$root/evidence"
mkdir -p "$evidence"
cd "$GITHUB_WORKSPACE"
{
  printf 'commit=%s\nrun=%s\nattempt=%s\nconclusion-before-upload=%s\n' "$GITHUB_SHA" "$GITHUB_RUN_ID" "$GITHUB_RUN_ATTEMPT" "$RESULT"
  git ls-files -z -- .github/native-final .github/native-chrome-pin .github/workflows/cli-0170-native-final.yml | xargs -0 shasum -a 256
} > "$evidence/workflow-provenance.txt"
snapshot="$RUNNER_TEMP/native-chrome-pin/evidence"
if [[ -d "$snapshot" ]]; then cp -R "$snapshot" "$evidence/chrome"; fi
for phase in pilot full checks; do
  out="$root/gate-output/$phase"
  if [[ -d "$out" ]]; then
    mkdir -p "$evidence/$phase"
    for file in meta.json samples.jsonl summary.json summary.md checks.json; do
      if [[ -f "$out/$file" ]]; then cp "$out/$file" "$evidence/$phase/"; fi
    done
  fi
done
if [[ -d "$root/native/apps/macos/.build" ]]; then
  binary=$(cd "$root/native" && swift build --package-path apps/macos -c release --show-bin-path)
  if [[ -f "$binary/WebKitDriver" ]]; then shasum -a 256 "$binary/WebKitDriver" > "$evidence/native-driver.sha256"; fi
fi
if [[ "$RESULT" == success ]]; then
  for file in {native,cli}-tree.txt {start,end}-toolchain.txt chrome/{start,end}-{runtime,process,files}.json installed-wheel.json build-receipt.json display-admission.json load-admission.jsonl full-quiet-boundary.jsonl full-runner-identity.json case-verdicts.json native-driver.sha256 full/{meta.json,samples.jsonl,summary.json} checks/checks.json; do
    test -s "$evidence/$file" || { echo "Missing $file"; exit 1; }
  done
fi
cd "$evidence"
find . -type f ! -name SHA256SUMS -exec shasum -a 256 '{}' + | LC_ALL=C sort -k2 > SHA256SUMS
shasum -a 256 -c SHA256SUMS
