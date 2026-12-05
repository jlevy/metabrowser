#!/bin/bash
set -euo pipefail
support="$GITHUB_WORKSPACE/.github/native-final"
evidence="$NATIVE_FINAL/evidence"
pins="$evidence/product-pins.json"
# Authenticate only the read-only artifact/API retrieval. All identities come from the frozen pins.
api="repos/$GITHUB_REPOSITORY/actions"
run=$(jq -er .producer_run "$pins")
attempt=$(jq -er .producer_attempt "$pins")
job=$(jq -er .producer_job "$pins")
artifact=$(jq -er .artifact_id "$pins")
gh api "$api/runs/$run/attempts/$attempt" > "$evidence/linux-run.json"
gh api "$api/jobs/$job" > "$evidence/linux-job.json"
gh api "$api/artifacts/$artifact" > "$evidence/linux-artifact.json"
jq -e --slurpfile p "$pins" '.id==$p[0].producer_run and .run_attempt==$p[0].producer_attempt and .head_sha==$p[0].producer_head and .head_branch==$p[0].producer_branch and .path==$p[0].producer_workflow and .event=="push"' "$evidence/linux-run.json" >/dev/null
jq -e --slurpfile p "$pins" '.id==$p[0].producer_job and .run_id==$p[0].producer_run and .run_attempt==$p[0].producer_attempt and .head_sha==$p[0].producer_head and (.labels|index("ubuntu-24.04")!=null) and ([.steps[]|select(.name=="Retain the wheel evidence before the separate backend run" and .conclusion=="success")]|length==1)' "$evidence/linux-job.json" >/dev/null
jq -e --slurpfile p "$pins" '.id==$p[0].artifact_id and .name==$p[0].artifact_name and .workflow_run.id==$p[0].producer_run and .workflow_run.head_sha==$p[0].producer_head and .digest==("sha256:"+$p[0].archive_sha256) and .expired==false' "$evidence/linux-artifact.json" >/dev/null
# A running job can publish its wheel before GitHub exposes its log.
if jq -e '.status=="completed"' "$evidence/linux-job.json" > /dev/null &&
   gh api --allow-escape-sequences "$api/jobs/$job/logs" > "$NATIVE_FINAL/linux-job.log"; then
  artifact_name=$(jq -er .artifact_name "$pins")
  zip_sha=$(jq -er .archive_sha256 "$pins")
  if digest_line=$(grep -F "SHA256 digest of uploaded artifact is $zip_sha" "$NATIVE_FINAL/linux-job.log") &&
     artifact_line=$(grep -F "Artifact $artifact_name successfully finalized. Artifact ID $artifact" "$NATIVE_FINAL/linux-job.log"); then
    printf '%s\n' "$digest_line" "$artifact_line" > "$evidence/linux-upload-receipt.txt"
  fi
fi
gh api "$api/artifacts/$artifact/zip" > "$NATIVE_FINAL/linux.zip"
unset GH_TOKEN
printf '%s  %s\n' "$(jq -er .archive_sha256 "$pins")" "$NATIVE_FINAL/linux.zip" | shasum -a 256 -c -
cd "$NATIVE_FINAL/cli"
uv python install 3.13.14
members="$NATIVE_FINAL/linux-members"
uv --config-file uv.toml run --no-project --offline --python 3.13.14 python -I "$support/extract-verified.py" "$NATIVE_FINAL/linux.zip" "$members"
jq -e --slurpfile p "$pins" '.candidate_commit==$p[0].cli_commit and .candidate_tree==$p[0].cli_tree and .wheel_sha256==$p[0].wheel_sha256 and .wheel_filename==$p[0].wheel_filename and .identical_second_wheel==true and .published==false' "$members/build-receipt.json" >/dev/null
jq -e --slurpfile p "$pins" '.roles.held.commit==$p[0].cli_commit and .roles.held.tree==$p[0].cli_tree' "$members/roles.json" >/dev/null
cp "$members"/{build-receipt.json,roles.json} "$evidence/"
cp "$members/SHA256SUMS" "$evidence/linux-members.sha256"
wheel=$(jq -er .wheel_filename "$pins")
wheel_path="$members/candidate/$wheel"
printf '%s  %s\n' "$(jq -er .wheel_sha256 "$pins")" "$wheel_path" | shasum -a 256 -c -
cmp "$wheel_path" "$members/dist/$wheel"
envdir="$NATIVE_FINAL/wheel-env"
UV_PROJECT_ENVIRONMENT="$envdir" uv --config-file uv.toml sync --python 3.13.14 --locked --no-dev --no-install-project
uv --config-file uv.toml pip install --no-index --no-deps --python "$envdir/bin/python" "$wheel_path"
uv --config-file uv.toml pip check --python "$envdir/bin/python"
uv --config-file uv.toml pip freeze --python "$envdir/bin/python" > "$evidence/installed-requirements.txt"
uv --config-file uv.toml run --offline --no-project --python "$envdir/bin/python" python -I "$support/check-installed.py" "$wheel_path" "$envdir" > "$evidence/installed-wheel.json"
"$envdir/bin/metab" --version > "$evidence/cli-version.txt"
shasum -a 256 uv.toml uv.lock "$envdir/bin/metab" > "$evidence/cli-lock-and-launcher.sha256"
printf 'FINAL_METAB=%s\n' "$envdir/bin/metab" >> "$GITHUB_ENV"
