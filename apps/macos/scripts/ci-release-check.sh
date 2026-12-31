#!/usr/bin/env bash
# Preflight checks for the `check` job of .github/workflows/macos-release.yml.
# Runs before the signing job (no secrets) to catch tagging mistakes early:
#   1. RELEASE_TAG is macos-v<VERSION> matching apps/macos/VERSION;
#   2. HEAD is on origin/main (or RELEASE_MAIN_REF);
#   3. apps/macos/release-notes/<VERSION>.md exists and is non-empty;
#   4. apps/macos/changelog.d/ contains no leftover fragments (only README.md);
#   5. MetabRequirement.isReleased is true;
#   6. no existing GitHub release for RELEASE_TAG already has assets attached.
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=common.sh
source scripts/common.sh
# shellcheck source=check-release-lib.sh
source scripts/check-release-lib.sh

tag="${RELEASE_TAG:?RELEASE_TAG must be set}"
main_ref="${RELEASE_MAIN_REF:-refs/remotes/origin/main}"

tag_version="$(version_of_tag "$tag")"
file_version="$(read_version)"
[[ "$tag_version" == "$file_version" ]] ||
  die "tag $tag names version $tag_version, but apps/macos/VERSION is $file_version"
require_release_checkout "$tag"
echo "ok: tag $tag matches apps/macos/VERSION ($file_version)"

if [[ "${SKIP_MAIN_ANCESTOR_CHECK:-0}" != 1 ]]; then
  git rev-parse --verify "$main_ref" >/dev/null 2>&1 ||
    git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
  git merge-base --is-ancestor HEAD "$main_ref" ||
    die "tagged commit $(git rev-parse HEAD) is not an ancestor of $main_ref"
  echo "ok: tagged commit $(git rev-parse HEAD) is on $main_ref"
fi

notes="release-notes/$file_version.md"
[[ -s "$notes" ]] || die "$notes is missing or empty"
echo "ok: release notes present at apps/macos/$notes"

leftover=()
for entry in changelog.d/*; do
  [[ -e "$entry" ]] || continue
  base="$(basename "$entry")"
  [[ "$base" == "README.md" ]] || leftover+=("$base")
done
if ((${#leftover[@]})); then
  die "apps/macos/changelog.d/ still has unreleased fragments: ${leftover[*]}"
fi
echo "ok: apps/macos/changelog.d/ has no leftover fragments"

metab_floor_released ||
  die "MetabRequirement.isReleased is false; publish the required metab CLI first"
echo "ok: MetabRequirement.isReleased is true"

if [[ "${SKIP_EXISTING_RELEASE_CHECK:-0}" != 1 ]]; then
  if existing="$(gh release view "$tag" --repo "$release_repository" --json assets 2>&1)"; then
    asset_count="$(jq -r '.assets | length' <<<"$existing")"
    ((asset_count == 0)) ||
      die "release $tag already exists with $asset_count asset(s); refusing to overwrite"
  elif [[ "$existing" != *"release not found"* && "$existing" != *"404"* ]]; then
    die "could not check whether release $tag already exists: $existing"
  fi
  echo "ok: no existing published release for $tag has assets"
fi
