#!/usr/bin/env bash
set -euo pipefail
inputs="$GITHUB_WORKSPACE/.github/cli-0170-qualification-preflight"
scratch="$RUNNER_TEMP/mb-qualification-preflight"
evidence="$scratch/wheel-evidence"
mkdir -p "$scratch"/{tmp,uv,cargo} "$evidence"/{published,earlier,candidate,dist}
export TMPDIR="$scratch/tmp" UV_CACHE_DIR="$scratch/uv" CARGO_TARGET_DIR="$scratch/cargo/candidate"
export UV_PYTHON=3.13.14
uv python install 3.13.14
published=$(jq -er .roles.published.commit "$inputs/roles.json")
earlier=$(jq -er .roles.earlier.commit "$inputs/roles.json")
candidate=$(jq -er .roles.held.commit "$inputs/roles.json")
candidate_tree=$(jq -er .roles.held.tree "$inputs/roles.json")
[[ "$published" =~ ^[a-f0-9]{40}$ && "$earlier" =~ ^[a-f0-9]{40}$ && "$candidate" =~ ^[a-f0-9]{40}$ ]]
test "$(git rev-parse 'v0.16.0^{commit}')" = "$published"
test "$(git rev-parse "$candidate^{tree}")" = "$candidate_tree"
git merge-base --is-ancestor "$earlier" "$candidate"
git diff --exit-code "$published" "$candidate" -- uv.lock uv.toml
git diff --exit-code "$earlier" "$candidate" -- uv.lock uv.toml package-lock.json devtools/bench_serving.py explorations/performance-loop/run.py explorations/performance-loop/probe.js
test "$(git rev-parse 'HEAD^1')" = "$candidate"
git worktree add --detach "$scratch/candidate" "$candidate"
git worktree add --detach "$scratch/control" "$published"
git worktree add --detach "$scratch/earlier" "$earlier"
{
  git -C "$scratch/candidate" show --no-patch --format=fuller HEAD
  uv --version
  node --version
  uv run --no-project --offline --python 3.13.14 python -VV
  uname -a
  printf 'ImageOS=%s ImageVersion=%s\n' "${ImageOS:-unknown}" "${ImageVersion:-unknown}"
} > "$evidence/build-host.txt"
cp "$inputs"/{roles.json,build.sh,backend.sh,backend.py,age-guard.py,paired-review.py,backend-review.py} "$evidence/"

for role in published earlier; do
  ref=$(jq -er --arg role "$role" '.roles[$role].commit' "$inputs/roles.json")
  tree=$(jq -er --arg role "$role" '.roles[$role].tree' "$inputs/roles.json")
  test "$(git rev-parse "$ref^{tree}")" = "$tree"
done
control_file=metabrowser-0.16.0-py3-none-any.whl
control_digest=$(jq -er .roles.published.wheel_sha256 "$inputs/roles.json")
curl --proto '=https' --fail --silent --show-error --retry 3 https://pypi.org/pypi/metabrowser/0.16.0/json > "$evidence/published-pypi.json"
control_url=$(jq -er --arg name "$control_file" --arg digest "$control_digest" \
  '.urls[]|select(.filename==$name and .digests.sha256==$digest and .yanked==false)|.url' "$evidence/published-pypi.json")
[[ "$control_url" == https://files.pythonhosted.org/* ]]
curl --proto '=https' --fail --silent --show-error --retry 3 "$control_url" -o "$evidence/published/$control_file"
printf '%s  %s\n' "$control_digest" "$evidence/published/$control_file" | sha256sum --check

(
  cd "$scratch/earlier"
  export CARGO_TARGET_DIR="$scratch/cargo/earlier"
  uv --config-file uv.toml sync --locked --all-extras --all-groups
  uv --config-file uv.toml build --clear --no-build-isolation --wheel --out-dir "$evidence/earlier"
  test -z "$(git status --porcelain)"
)
earlier_wheels=("$evidence"/earlier/metabrowser-*.whl)
test "${#earlier_wheels[@]}" = 1
earlier_digest=$(jq -er .roles.earlier.wheel_sha256 "$inputs/roles.json")
printf '%s  %s\n' "$earlier_digest" "${earlier_wheels[0]}" | sha256sum --check

(
  cd "$scratch/candidate"
  uv --config-file uv.toml sync --locked --all-extras --all-groups
  uv --config-file uv.toml build --clear --no-build-isolation --out-dir "$evidence/dist"
  uv --config-file uv.toml build --clear --no-build-isolation --out-dir "$evidence/candidate"
  test -z "$(git status --porcelain)"
)
candidate_wheels=("$evidence"/candidate/metabrowser-*.whl)
reproduced_wheels=("$evidence"/dist/metabrowser-*.whl)
sdists=("$evidence"/dist/metabrowser-*.tar.gz)
test "${#candidate_wheels[@]}" = 1
test "${#reproduced_wheels[@]}" = 1
test "${#sdists[@]}" = 1
cmp "${candidate_wheels[0]}" "${reproduced_wheels[0]}"
duplicate_sdist="$evidence/candidate/$(basename "${sdists[0]}")"
test -f "$duplicate_sdist"
rm -- "$duplicate_sdist"
# uv writes these output-directory markers. They are not distribution artifacts,
# and GitHub's artifact uploader skips hidden paths by default.
for directory in earlier candidate dist; do
  rm -f -- "$evidence/$directory/.gitignore"
done
candidate_digest=$(sha256sum "${candidate_wheels[0]}" | cut -d' ' -f1)
sdist_digest=$(sha256sum "${sdists[0]}" | cut -d' ' -f1)
jq -n --arg commit "$candidate" --arg tree "$candidate_tree" --arg digest "$candidate_digest" \
  --arg sdist "$sdist_digest" --arg wheel "$(basename "${candidate_wheels[0]}")" \
  '{candidate_commit:$commit,candidate_tree:$tree,wheel_sha256:$digest,wheel_filename:$wheel,sdist_sha256:$sdist,identical_second_wheel:true,published:false}' \
  > "$evidence/build-receipt.json"
(
  cd "$evidence"
  find . -type f ! -path './SHA256SUMS' -print0 | sort -z | xargs -0 -r sha256sum > SHA256SUMS
)
