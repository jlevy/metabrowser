#!/usr/bin/env bash
set -euo pipefail
support="$RUNNER_TEMP/mb-statistical"
diag="$GITHUB_WORKSPACE/.github/statistical-diagnostic"
mkdir -p "$support"/{tmp,uv,cargo,evidence,wheels}
export TMPDIR="$support/tmp" UV_CACHE_DIR="$support/uv" CARGO_TARGET_DIR="$support/cargo/held"
export UV_PYTHON=3.13.14 PYTHONDONTWRITEBYTECODE=1
export PYTEST_ADDOPTS='-o tmp_path_retention_policy=failed -o tmp_path_retention_count=1'
mkdir -p "$support/evidence/prepared"
cp -R "$diag/." "$support/evidence/prepared/"
(
  cd "$diag"
  sha256sum --check SHA256SUMS
  node validate.cjs
)
node "$diag/tool-readiness.cjs" "$support/evidence/tool-readiness.json"
uv python install 3.13.14
command -v xvfb-run

artifact=$(jq -er .id "$diag/wheel-receipt.json")
producer=$(jq -er .run "$diag/wheel-receipt.json")
producer_head=$(jq -er .head "$diag/wheel-receipt.json")
zip_digest=$(jq -er .zip_sha256 "$diag/wheel-receipt.json")
[[ "$artifact" =~ ^[0-9]+$ && "$producer" =~ ^[0-9]+$ && "$producer_head" =~ ^[a-f0-9]{40}$ && "$zip_digest" =~ ^[a-f0-9]{64}$ ]]
gh api "repos/jlevy/metabrowser/actions/artifacts/$artifact" > "$support/evidence/wheel-artifact.json"
jq -e --argjson id "$artifact" --argjson run "$producer" --arg head "$producer_head" --arg digest "sha256:$zip_digest" \
  '.id==$id and .expired==false and .workflow_run.id==$run and .workflow_run.head_sha==$head and .digest==$digest' \
  "$support/evidence/wheel-artifact.json"
gh api "repos/jlevy/metabrowser/actions/artifacts/$artifact/zip" > "$support/wheels.zip"
unset GH_TOKEN
printf '%s  %s\n' "$zip_digest" "$support/wheels.zip" | sha256sum --check
for role in published earlier held; do
  member=$(jq -er --arg role "$role" '.wheel_members[$role]' "$diag/wheel-receipt.json")
  [[ "$member" =~ ^(published|earlier|candidate)/metabrowser-[A-Za-z0-9.+-]+\.whl$ ]]
  wheel="$support/wheels/$(basename "$member")"
  test "$(unzip -Z1 "$support/wheels.zip" | grep -Fx -- "$member" | wc -l)" -eq 1
  unzip -p "$support/wheels.zip" "$member" > "$wheel"
  expected=$(jq -er --arg role "$role" '.roles[$role].wheel_sha256' "$diag/frozen-identities.json")
  printf '%s  %s\n' "$expected" "$wheel" | sha256sum --check
  printf '%s\n' "$wheel" > "$support/$role.wheel-path"
  printf '%s  %s\n' "$expected" "$(basename "$wheel")" >> "$support/evidence/wheels.sha256"
done
for member in build-receipt.json SHA256SUMS build-host.txt published-pypi.json; do
  test "$(unzip -Z1 "$support/wheels.zip" | grep -Fx -- "$member" | wc -l)" -eq 1
  unzip -p "$support/wheels.zip" "$member" > "$support/evidence/wheel-preflight-$member"
done
build_receipt_hash=$(jq -er .build_receipt_sha256 "$diag/frozen-identities.json")
printf '%s  %s\n' "$build_receipt_hash" "$support/evidence/wheel-preflight-build-receipt.json" | sha256sum --check

held=$(jq -er .roles.held.commit "$diag/frozen-identities.json")
earlier=$(jq -er .roles.earlier.commit "$diag/frozen-identities.json")
published=$(jq -er .roles.published.commit "$diag/frozen-identities.json")
corpus_commit=$(jq -er .corpus_source.commit "$diag/pins.json")
corpus_tree=$(jq -er .corpus_source.tree "$diag/pins.json")
for role in published earlier held; do
  commit=$(jq -er --arg role "$role" '.roles[$role].commit' "$diag/frozen-identities.json")
  tree=$(jq -er --arg role "$role" '.roles[$role].tree' "$diag/frozen-identities.json")
  test "$(git rev-parse "$commit^{tree}")" = "$tree"
done
test "$(git rev-parse 'v0.16.0^{commit}')" = "$published"
test "$(git rev-parse 'HEAD^1')" = "be70a85e860b638208a808510e8de228d6caabdd"
test "$(git rev-parse 'HEAD^1^{tree}')" = "26200b695acf216ea49d2ed747294c7c557932d9"
test "$(git rev-parse 'HEAD^1^1')" = "$held"
test "$(git rev-parse "$corpus_commit^{tree}")" = "$corpus_tree"
git diff --exit-code "$earlier" "$held" -- uv.lock uv.toml package-lock.json devtools/bench_serving.py explorations/performance-loop/probe.js explorations/performance-loop/run.py
git worktree add --detach "$support/held" "$held"
git worktree add --detach "$support/corpus-source" "$corpus_commit"
(
  cd "$support/corpus-source"
  export CARGO_TARGET_DIR="$support/cargo/corpus-source"
  uv --config-file uv.toml sync --locked --all-extras --all-groups
  npm ci
  uv --config-file uv.toml run --frozen python -c 'import sys; from pathlib import Path; from devtools.bench_serving import build_project_corpus; print(build_project_corpus(Path(sys.argv[1]), 10))' "$support/project-10"
  test -z "$(git status --porcelain)"
)
jq -e .corpus_source "$diag/pins.json" > "$support/evidence/corpus-source.json"
cd "$support/held"
uv --config-file uv.toml sync --locked --all-extras --all-groups
UV_PROJECT_ENVIRONMENT="$support/browser-env" uv --config-file uv.toml sync --locked --no-dev --no-install-project
uv --config-file uv.toml pip list --format json --python "$support/browser-env/bin/python" > "$support/evidence/runtime-dependencies.json"
uv --config-file uv.toml run --frozen python -c 'import sys; assert sys.version_info[:3] == (3,13,14); print(sys.version)' > "$support/evidence/python-identity.txt"
uv --config-file uv.toml run --frozen python explorations/performance-loop/run.py count "$support/project-10" > "$support/evidence/count.txt"
cp "$support/project-10/.bench-corpus.json" "$support/evidence/corpus.json"
jq -e --slurpfile pins "$diag/pins.json" \
  '.shape==$pins[0].corpus_source.shape and .projects==$pins[0].corpus_source.projects and .files==$pins[0].corpus_source.raw_files and .dirs==$pins[0].corpus_source.raw_dirs' \
  "$support/evidence/corpus.json" >/dev/null
bash "$diag/install-chrome.sh" "$support/chrome" "$support/evidence"
xvfb-run -a -s '-screen 0 1920x1200x24' node "$diag/browser-identity.cjs" "$(cat "$support/chrome/browser.path")" "$support/evidence/browser-identity.json"
node "$diag/host-identity.cjs" "$support" "$SHARD_ID"
test -z "$(git status --porcelain)"
