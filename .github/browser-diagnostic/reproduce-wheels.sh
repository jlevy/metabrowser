#!/usr/bin/env bash
set -euo pipefail
scratch="$RUNNER_TEMP/mb-statistical-preflight"
evidence="$scratch/evidence"
mkdir -p "$scratch"/{tmp,uv,cargo} "$evidence"/{published,earlier,final}
export TMPDIR="$scratch/tmp" UV_CACHE_DIR="$scratch/uv" CARGO_TARGET_DIR="$scratch/cargo"

published=86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
earlier=3de43c92c72bdee07e7ae52a1a3a46b286cb5790
final=9a462dbf8d2407302185bd78c51c0beaaee5361c
published_tree=4faa154bcbc76fad9500293494a40c873113c59b
earlier_tree=3091e973926b465dd6f6b09b8ce3e7b114750c06
final_tree=2548ea6de7f23b32aab96929f129cc94f979de7a
published_sha=4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795
earlier_sha=8d976c21f3c9d7bd26b3343c5380c4fd643e3103d6a5482f283a03f244226ba6
final_sha=a2e1b3950fb723445c38e95b30d4f0a5cd80c80be9780d7d2a0fc0ba3cb380ec

uv python install 3.13.14
{
  node --version
  uv --version
  uv run --no-project --offline --python 3.13.14 python -VV
  lscpu | grep -E '^(CPU\(s\)|Model name|Architecture):'
  printf 'ImageOS=%s ImageVersion=%s\n' "${ImageOS:-unknown}" "${ImageVersion:-unknown}"
} > "$evidence/host.txt"
cp .github/browser-diagnostic/reproduce-wheels.sh "$evidence/"
cp .github/workflows/cli-0170-browser-diagnostic.yml "$evidence/"

test "$(git rev-parse 'v0.16.0^{commit}')" = "$published"
for role in published earlier final; do
  ref="${!role}"
  tree_var="${role}_tree"
  test "$(git rev-parse "$ref^{tree}")" = "${!tree_var}"
  git diff --exit-code "$published" "$ref" -- uv.lock uv.toml
  printf '%s\t%s\t%s\n' "$role" "$ref" "${!tree_var}" >> "$evidence/sources.tsv"
done

curl --fail --silent --show-error --retry 3 https://pypi.org/pypi/metabrowser/0.16.0/json > "$evidence/published-pypi.json"
file=metabrowser-0.16.0-py3-none-any.whl
url=$(jq -er --arg hash "$published_sha" --arg file "$file" '.urls[] | select(.digests.sha256==$hash and .filename==$file and .yanked==false) | .url' "$evidence/published-pypi.json")
[[ "$url" == https://files.pythonhosted.org/* ]]
curl --proto '=https' --fail --silent --show-error --retry 3 "$url" -o "$evidence/published/$file"

for role in earlier final; do
  git worktree add --detach "$scratch/$role" "${!role}"
  (
    cd "$scratch/$role"
    uv --config-file uv.toml sync --locked --all-extras --all-groups
    uv --config-file uv.toml build --clear --no-build-isolation --wheel --out-dir "$evidence/$role"
    test -z "$(git status --porcelain)"
  )
done

cd "$evidence"
for role in published earlier final; do
  wheels=("$role/"*.whl)
  test "${#wheels[@]}" -eq 1
  sha_var="${role}_sha"
  printf '%s  %s\n' "${!sha_var}" "${wheels[0]}" >> expected-wheels.sha256
done
sha256sum --check expected-wheels.sha256 | tee attestation.txt
