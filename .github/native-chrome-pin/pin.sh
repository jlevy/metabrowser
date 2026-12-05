#!/bin/bash
set -euo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && $(uname -sm) == "Darwin arm64" ]] || {
  echo 'Requires an ephemeral GitHub-hosted Apple silicon runner.' >&2
  exit 1
}
here=$(cd "$(dirname "$0")" && pwd -P)
root="${RUNNER_TEMP:?}/native-chrome-pin"
evidence="$root/evidence"
export TMPDIR="$root/tmp" CARGO_TARGET_DIR="$root/cargo-target" UV_CACHE_DIR="$root/uv-cache"
volume="$root/mount"
bundle="$volume/Google Chrome.app"
source_app='/Applications/Google Chrome.app'
case "${1:-}" in
  start)
    mkdir -m 700 "$root"
    mkdir "$evidence" "$volume" "$root/stage" "$root/tmp"
    node "$here/identity.mjs" files "$source_app" > "$evidence/source-before.json"
    /usr/bin/ditto "$source_app" "$root/stage/Google Chrome.app"
    node "$here/identity.mjs" files "$source_app" > "$evidence/source-after.json"
    cmp "$evidence/source-before.json" "$evidence/source-after.json"
    node "$here/identity.mjs" clean-stage "$evidence/source-after.json" > "$evidence/stage-metadata.json"
    /usr/bin/hdiutil create -quiet -fs APFS -format UDRO -volname 'Chrome Readiness' \
      -srcfolder "$root/stage" "$root/snapshot.dmg"
    /usr/bin/hdiutil attach -quiet -readonly -nobrowse -noautoopen -mountpoint "$volume" "$root/snapshot.dmg"
    node "$here/identity.mjs" files "$bundle" > "$evidence/start-files.json"
    node "$here/identity.mjs" compare-copy "$evidence"
    node "$here/identity.mjs" probe "$bundle" "$evidence/start-process.json" > "$evidence/start-runtime.json"
    printf 'CHROME_BIN=%s\n' "$bundle/Contents/MacOS/Google Chrome" >> "${GITHUB_ENV:?}"
    ;;
  end)
    [[ "${CHROME_BIN:?}" == "$bundle/Contents/MacOS/Google Chrome" ]]
    node "$here/identity.mjs" probe "$bundle" "$evidence/end-process.json" > "$evidence/end-runtime.json"
    node "$here/identity.mjs" files "$bundle" > "$evidence/end-files.json"
    cmp "$evidence/start-files.json" "$evidence/end-files.json"
    cmp "$evidence/start-runtime.json" "$evidence/end-runtime.json"
    ;;
  detach)
    if [[ -d "$bundle" ]]; then /usr/bin/hdiutil detach -quiet "$volume"; fi
    ;;
  *) exit 64 ;;
esac
