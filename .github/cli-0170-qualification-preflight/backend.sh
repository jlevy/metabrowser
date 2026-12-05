#!/usr/bin/env bash
set -euo pipefail
inputs="$GITHUB_WORKSPACE/.github/cli-0170-qualification-preflight"
scratch="$RUNNER_TEMP/mb-qualification-preflight"
wheel_evidence="$scratch/wheel-evidence"
backend_evidence="$scratch/evidence"
mkdir -p "$backend_evidence"
export TMPDIR="$scratch/tmp" UV_CACHE_DIR="$scratch/uv" CARGO_TARGET_DIR="$scratch/cargo/candidate"
export UV_PYTHON=3.13.14 PYTHONDONTWRITEBYTECODE=1
export XDG_CACHE_HOME="$scratch/cache" XDG_CONFIG_HOME="$scratch/config" METABROWSER_STATE_DIR="$scratch/state"
unset PYTHONPATH METABROWSER_REQUEST_LOG GH_TOKEN GITHUB_TOKEN
cd "$scratch/candidate"
for side in control candidate; do
  role=$side
  if [[ "$side" = control ]]; then role=published; fi
  wheels=("$wheel_evidence/$role"/metabrowser-*.whl)
  test "${#wheels[@]}" -eq 1 && test -f "${wheels[0]}"
  (
    cd "$scratch/$side"
    UV_PROJECT_ENVIRONMENT="$scratch/$side-env" uv --config-file uv.toml sync --locked --no-dev --no-install-project
    uv --config-file uv.toml pip install --no-deps --compile-bytecode --python "$scratch/$side-env/bin/python" "${wheels[0]}"
    uv --config-file uv.toml pip check --python "$scratch/$side-env/bin/python"
    version="$(basename "${wheels[0]}" | cut -d- -f2)"
    test "$("$scratch/$side-env/bin/metab" --version)" = "metab $version"
    uv --config-file uv.toml run --no-project --python "$scratch/$side-env/bin/python" python -VV > "$backend_evidence/$side-python.txt"
    uv --config-file uv.toml pip list --format json --python "$scratch/$side-env/bin/python" > "$backend_evidence/$side-dependencies.json"
  )
done
cmp "$backend_evidence/control-python.txt" "$backend_evidence/candidate-python.txt"
cp "$wheel_evidence"/{build-receipt.json,SHA256SUMS} "$backend_evidence/"
mv "$backend_evidence/SHA256SUMS" "$backend_evidence/wheel-evidence.sha256"
py=(uv --config-file uv.toml run --frozen python)
corpus_commit=$(jq -er .corpus_source.commit "$inputs/roles.json")
corpus_tree=$(jq -er .corpus_source.tree "$inputs/roles.json")
test "$(git rev-parse "$corpus_commit^{tree}")" = "$corpus_tree"
git worktree add --detach "$scratch/corpus-source" "$corpus_commit"
(
  cd "$scratch/corpus-source"
  export CARGO_TARGET_DIR="$scratch/cargo/corpus-source"
  uv --config-file uv.toml sync --locked --all-extras --all-groups
  npm ci
  "${py[@]}" -c 'import sys; from pathlib import Path; from devtools.bench_serving import build_project_corpus; print(build_project_corpus(Path(sys.argv[1]), 10))' "$scratch/project-10"
  test -z "$(git status --porcelain)"
)
jq -e .corpus_source "$inputs/roles.json" > "$backend_evidence/corpus-source.json"
cp "$scratch/project-10/.bench-corpus.json" "$backend_evidence/corpus.json"
jq -e --slurpfile pins "$inputs/roles.json" \
  '.shape==$pins[0].corpus_source.shape and .projects==$pins[0].corpus_source.projects and .files==$pins[0].corpus_source.raw_files and .dirs==$pins[0].corpus_source.raw_dirs' \
  "$backend_evidence/corpus.json" >/dev/null
"${py[@]}" explorations/performance-loop/run.py count "$scratch/project-10" > "$backend_evidence/count.txt"
test "$(awk '/^files / {gsub(/,/, "", $2); print $2}' "$backend_evidence/count.txt")" = "$(jq -er .corpus_source.visible_files "$inputs/roles.json")"
test "$(awk '/^dirs / {gsub(/,/, "", $2); print $2}' "$backend_evidence/count.txt")" = "$(jq -er .corpus_source.visible_dirs "$inputs/roles.json")"
wait_for_idle() {
  for _ in {1..24}; do
    cat /proc/loadavg >> "$1"
    if awk '$1 < 1.1 {pass=1} END {exit !pass}' /proc/loadavg; then return 0; fi
    sleep 5
  done
  printf 'Unable to reach 1-minute load below 1.1.\n' >&2
  return 1
}
# The full age guard includes the wait before the command.
quiet_command="$(declare -f wait_for_idle)"
quiet_command+=$'\nset -euo pipefail\nwait_for_idle "$1"\nshift\nexec "$@"'
backend_status=0
"${py[@]}" "$inputs/age-guard.py" "$scratch" 10 --phase backend --pairs 5 -- \
  bash -c "$quiet_command" backend-after-age-preflight "$backend_evidence/load-before-runs.txt" \
  "${py[@]}" "$inputs/backend.py" "$scratch" 10 5 \
  > "$backend_evidence/backend.log" 2>&1 || backend_status=$?
test "$backend_status" -le 1
"${py[@]}" "$inputs/backend-review.py" "$backend_evidence" --retry-indices > "$backend_evidence/retry-indices.txt"
while IFS= read -r original; do
  [[ "$original" =~ ^[1-5]$ ]]
  backend_status=0
  "${py[@]}" "$inputs/age-guard.py" "$scratch" 10 --phase "backend-retry-$original" --pairs 1 -- \
    bash -c "$quiet_command" backend-after-age-preflight "$backend_evidence/load-before-runs.txt" \
    "${py[@]}" "$inputs/backend.py" "$scratch" 10 5 --retry "$original" \
    > "$backend_evidence/backend-retry-$original.log" 2>&1 || backend_status=$?
  test "$backend_status" -le 1
done < "$backend_evidence/retry-indices.txt"
"${py[@]}" "$inputs/backend-review.py" "$backend_evidence"
