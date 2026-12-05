#!/bin/bash
set -euo pipefail
pins="$GITHUB_WORKSPACE/.github/native-final/product-pins.json"
jq -e '
  ([.native_commit,.native_tree,.cli_commit,.cli_tree,.producer_head] | all(test("^[0-9a-f]{40}$"))) and
  ([.producer_run,.producer_attempt,.producer_job,.artifact_id] | all(type=="number" and .>0 and floor==.)) and
  ([.archive_sha256,.wheel_sha256] | all(test("^[0-9a-f]{64}$"))) and
  ([.producer_branch,.artifact_name] | all(type=="string" and length>0)) and
  (.producer_workflow | test("^\\.github/workflows/[a-zA-Z0-9._-]+\\.yml$")) and
  (.wheel_filename | test("^metabrowser-[0-9a-zA-Z.+!_]+-py3-none-any\\.whl$"))' "$pins" >/dev/null
root="$RUNNER_TEMP/native-final"
mkdir -m 700 "$root"
mkdir -p "$root"/{evidence,tmp,uv,cargo}
for role in native cli; do
  sha=$(jq -er ".${role}_commit" "$pins")
  tree=$(jq -er ".${role}_tree" "$pins")
  test "$(git rev-parse "$sha^{tree}")" = "$tree"
  git worktree add --detach "$root/$role" "$sha"
  git -C "$root/$role" ls-tree -r HEAD > "$root/evidence/$role-tree.txt"
done
test "$(git rev-parse HEAD^1)" = "$(jq -er .native_commit "$pins")"
git diff --exit-code HEAD^1 HEAD -- ':!/.github/native-final/**' ':!/.github/native-chrome-pin/**' ':!/.github/workflows/cli-0170-native-final.yml'
cp "$pins" "$root/evidence/"
cp "$GITHUB_WORKSPACE/.github/native-final/approved-host.json" "$root/evidence/"
git rev-parse HEAD 'HEAD^{tree}' > "$root/evidence/workflow-tree.txt"
printf 'NATIVE_FINAL=%s\nNATIVE_TREE_DIR=%s\nTMPDIR=%s\nUV_CACHE_DIR=%s\nCARGO_TARGET_DIR=%s\n' "$root" "$root/native" "$root/tmp" "$root/uv" "$root/cargo" >> "$GITHUB_ENV"
