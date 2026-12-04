set -euo pipefail
support="$RUNNER_TEMP/mb-phase-attribution"
mkdir -p "$support"/{tmp,uv,cargo,evidence}
export TMPDIR="$support/tmp" UV_CACHE_DIR="$support/uv" CARGO_TARGET_DIR="$support/cargo"
export PYTEST_ADDOPTS='-o tmp_path_retention_policy=failed -o tmp_path_retention_count=1'
control=86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
candidate=491b1ed959a74c6b4c8f3934b5b4295bb6e31225
control_hash=4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795
test "$(git rev-parse 'v0.16.0^{commit}')" = "$control"
test "$(git rev-parse "$candidate^{tree}")" = b37f6a99ccdbc2f9323a8037f5b74bd40c0f6abf
node --check .github/phase-attribution/run.mjs
node --check .github/phase-attribution/evidence.mjs
node --test .github/phase-attribution/event-phases.test.mjs
cp .github/phase-attribution/* "$support/evidence/"
cp .github/workflows/cli-0170-phase-attribution.yml "$support/evidence/"
for side in control candidate; do
  ref="${!side}"
  test "$(git rev-parse "$ref^{commit}")" = "$ref"
  git diff --exit-code "$control" "$ref" -- uv.lock uv.toml
  git worktree add --detach "$support/$side" "$ref"
  git show --no-patch --format=fuller "$ref" >> "$support/evidence/source-commits.txt"
  git rev-parse "$ref^{tree}" >> "$support/evidence/source-trees.txt"
done
for side in candidate; do
  (
    cd "$support/$side"
    CARGO_TARGET_DIR="$support/cargo/$side" uv --config-file uv.toml sync --locked --all-extras --all-groups
    CARGO_TARGET_DIR="$support/cargo/$side" uv --config-file uv.toml build --clear --no-build-isolation --wheel --out-dir "$support/$side-wheel"
    test -z "$(git status --porcelain)"
  )
done
mkdir -p "$support/control-wheel"
curl --fail --silent --show-error --retry 3 https://pypi.org/pypi/metabrowser/0.16.0/json > "$support/evidence/control-pypi.json"
file=metabrowser-0.16.0-py3-none-any.whl
url="$(jq -er --arg hash "$control_hash" --arg file "$file" '.urls[] | select(.digests.sha256==$hash and .filename==$file and .yanked==false) | .url' "$support/evidence/control-pypi.json")"
[[ "$url" == https://files.pythonhosted.org/* ]]
curl --proto '=https' --fail --silent --show-error --retry 3 "$url" -o "$support/control-wheel/$file"
echo "$control_hash  $support/control-wheel/$file" | sha256sum --check
cd "$support/candidate"
UV_PROJECT_ENVIRONMENT="$support/runtime" uv --config-file uv.toml sync --locked --no-dev --no-install-project
uv --config-file uv.toml pip list --format json --python "$support/runtime/bin/python" > "$support/evidence/runtime-dependencies.json"
uv run --no-project --python "$support/runtime/bin/python" python -VV > "$support/evidence/python.txt"
for side in control candidate; do
  wheel=("$support/$side-wheel"/*.whl)
  test "${#wheel[@]}" -eq 1
  printf '%s\n' "${wheel[0]}" > "$support/$side.wheel-path"
  sha256sum "${wheel[0]}" >> "$support/evidence/wheels.sha256"
done
npm ci
uv --config-file uv.toml run --frozen python -c 'import sys; from pathlib import Path; from devtools.bench_serving import build_project_corpus; print(build_project_corpus(Path(sys.argv[1]), 10))' "$support/project-10"
cp "$support/project-10/.bench-corpus.json" "$support/evidence/corpus.json"
# The standard counter traverses the same corpus before any diagnostic observation.
uv --config-file uv.toml run --frozen python explorations/performance-loop/run.py count "$support/project-10" > "$support/evidence/count.txt"
{
  uname -srmo
  lscpu | grep -E '^(CPU\(s\)|Model name|Architecture):'
  node --version
  uv --version
  google-chrome --version
  printf 'ImageOS=%s ImageVersion=%s\n' "${ImageOS:-unknown}" "${ImageVersion:-unknown}"
  git -C "$GITHUB_WORKSPACE" rev-parse HEAD
} > "$support/evidence/host.txt"

sha256sum explorations/performance-loop/capture-browser.js explorations/performance-loop/pr-cdp.mjs devtools/bench_serving.py uv.lock uv.toml package-lock.json > "$support/evidence/runtime-inputs.sha256"
