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
cp "$GITHUB_WORKSPACE/.github/workflows/cli-0170-statistical.yml" "$support/evidence/prepared/"
(
  cd "$diag"
  sha256sum --check SHA256SUMS
  node smoke.cjs
)
test "$(node --version)" = v24.18.0
test "$(uv --version)" = 'uv 0.11.26'
uv python install 3.13.14
command -v xvfb-run

# Reuse the independently reproduced, authenticated wheels. No matrix rebuilds.
gh api repos/jlevy/metabrowser/actions/artifacts/15910701883 > "$support/evidence/wheel-artifact.json"
jq -e '.id==15910701883 and .expired==false and .workflow_run.id==47468653478 and .workflow_run.head_sha=="92970b0b1ad58cd235a0e077b23960b396f178f9" and .digest=="sha256:07cb39ce7a6b4ec173ecdaeb71188e36162a346953d1c9f5ca7add2876d09771"' "$support/evidence/wheel-artifact.json"
gh api repos/jlevy/metabrowser/actions/artifacts/15910701883/zip > "$support/wheels.zip"
printf '%s  %s\n' 07cb39ce7a6b4ec173ecdaeb71188e36162a346953d1c9f5ca7add2876d09771 "$support/wheels.zip" | sha256sum --check
unset GH_TOKEN
for pair in \
  published:published/metabrowser-0.16.0-py3-none-any.whl \
  earlier:earlier/metabrowser-0.17.0.dev302+3de43c9-py3-none-any.whl \
  held:final/metabrowser-0.17.0.dev316+9a462db-py3-none-any.whl; do
  role="${pair%%:*}"; member="${pair#*:}"; wheel="$support/wheels/$(basename "$member")"
  test "$(unzip -Z1 "$support/wheels.zip" | grep -Fx -- "$member" | wc -l)" -eq 1
  unzip -p "$support/wheels.zip" "$member" > "$wheel"
  expected="$(node -e 'console.log(require(process.argv[1]).roles[process.argv[2]].wheel_sha256)' "$diag/pins.json" "$role")"
  printf '%s  %s\n' "$expected" "$wheel" | sha256sum --check
  printf '%s\n' "$wheel" > "$support/$role.wheel-path"
  printf '%s  %s\n' "$expected" "$(basename "$wheel")" >> "$support/evidence/wheels.sha256"
done
for member in sources.tsv expected-wheels.sha256 attestation.txt reproduce-wheels.sh published-pypi.json; do
  unzip -p "$support/wheels.zip" "$member" > "$support/evidence/wheel-preflight-$member"
done

held=9a462dbf8d2407302185bd78c51c0beaaee5361c
node - "$diag/pins.json" "$support/evidence/source-pins.json" <<'NODE'
const fs=require("node:fs"),cp=require("node:child_process"),assert=require("node:assert/strict");
const pins=JSON.parse(fs.readFileSync(process.argv[2]));
for(const role of Object.values(pins.roles)) assert.equal(cp.execFileSync("git",["rev-parse",`${role.source}^{tree}`],{encoding:"utf8"}).trim(),role.tree);
fs.writeFileSync(process.argv[3],JSON.stringify(pins.roles,null,2)+"\n",{flag:"wx"});
NODE
test "$(git rev-parse "$held^{tree}")" = 2548ea6de7f23b32aab96929f129cc94f979de7a
test "$(git rev-parse 'v0.16.0^{commit}')" = 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
git diff --exit-code 3de43c92c72bdee07e7ae52a1a3a46b286cb5790 "$held" -- uv.lock uv.toml package-lock.json devtools/bench_serving.py explorations/performance-loop/capture-browser.js explorations/performance-loop/probe.js explorations/performance-loop/run.py
git worktree add --detach "$support/held" "$held"
cd "$support/held"
# The corpus copies these exact full locked dependency trees, as exp-152 did.
uv --config-file uv.toml sync --locked --all-extras --all-groups
npm ci
UV_PROJECT_ENVIRONMENT="$support/browser-env" uv --config-file uv.toml sync --locked --no-dev --no-install-project
uv --config-file uv.toml pip list --format json --python "$support/browser-env/bin/python" > "$support/evidence/runtime-dependencies.json"
uv --config-file uv.toml run --frozen python -c 'import sys; assert sys.version_info[:3] == (3,13,14); print(sys.version)' > "$support/evidence/python-identity.txt"
uv --config-file uv.toml run --frozen python -c 'import sys; from pathlib import Path; from devtools.bench_serving import build_project_corpus; print(build_project_corpus(Path(sys.argv[1]), 10))' "$support/project-10"
uv --config-file uv.toml run --frozen python explorations/performance-loop/run.py count "$support/project-10" > "$support/evidence/count.txt"
cp "$support/project-10/.bench-corpus.json" "$support/evidence/corpus.json"
bash "$diag/install-chrome.sh" "$support/chrome" "$support/evidence"
xvfb-run -a -s '-screen 0 1920x1200x24' node "$diag/browser-identity.cjs" "$(cat "$support/chrome/browser.path")" "$support/evidence/browser-identity.json"
node "$diag/host-identity.cjs" "$support" "$SHARD_ID"
test -z "$(git status --porcelain)"
