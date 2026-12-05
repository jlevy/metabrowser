#!/bin/bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "$(uname -m)" = arm64
test "$(xcodebuild -version | head -n 1)" = 'Xcode 26.6'
support="$GITHUB_WORKSPACE/.github/native-package-review"
pins="$support/product-pins.json"
root="$RUNNER_TEMP/native-package-review"
umask 077
mkdir "$root"
mkdir -p "$root"/{evidence,tmp,uv,cargo,application}
native=$(jq -er .native_commit "$pins")
cli=$(jq -er .cli_commit "$pins")
draft=92526da4c8be5b0b9dd0a3341106f9c4f27d026e
test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
test "$(git show -s --format=%P HEAD)" = "$native"
git diff --exit-code "$native" HEAD -- ':!/.github/native-package-review/**' ':!/.github/workflows/cli-0170-native-package-review.yml'
test "$(git show -s --format=%P "$native")" = "$cli $draft"
for role in native cli; do
  commit=$(jq -er ".${role}_commit" "$pins")
  test "$(git rev-parse "$commit^{tree}")" = "$(jq -er ".${role}_tree" "$pins")"
  git worktree add --detach "$root/$role" "$commit"
done
paths=(
  apps/macos/Resources/Info.plist
  apps/macos/Sources/ShellCore/Setup/MetabVersion.swift
  apps/macos/Tests/ShellCoreTests/MetabVersionTests.swift
  apps/macos/changelog.d/mb-8bnq.md
  apps/macos/changelog.d/mb-k7ej.md
  apps/macos/release-notes/0.1.0.md
  docs/guide-installation.md
)
git diff --name-only "$cli" "$native" | LC_ALL=C sort > "$root/evidence/native-delta.txt"
printf '%s\n' "${paths[@]}" | LC_ALL=C sort | cmp - "$root/evidence/native-delta.txt"
git diff --exit-code "$draft" "$native" -- "${paths[@]}"
cp "$pins" "$root/evidence/"
cp "$root/native/apps/macos/release-notes/0.1.0.md" "$root/evidence/release-notes-0.1.0.md"
mkdir "$root/evidence/protocol"
ditto "$support" "$root/evidence/protocol"
cp .github/workflows/cli-0170-native-package-review.yml "$root/evidence/protocol/"
(sw_vers; xcodebuild -version; uname -m) > "$root/evidence/host.txt"
printf 'native=%s\nnative_tree=%s\ncli=%s\nworkflow=%s\nrun=%s\nattempt=%s\n' "$native" "$(git rev-parse "$native^{tree}")" "$cli" "$GITHUB_SHA" "$GITHUB_RUN_ID" "$GITHUB_RUN_ATTEMPT" > "$root/evidence/context.txt"
printf 'NATIVE_FINAL=%s\nTMPDIR=%s\nUV_CACHE_DIR=%s\nCARGO_TARGET_DIR=%s\n' "$root" "$root/tmp" "$root/uv" "$root/cargo" >> "$GITHUB_ENV"
