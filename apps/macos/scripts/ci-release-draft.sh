#!/usr/bin/env bash
# Verifies downloaded release assets and creates the draft GitHub release in the `draft`
# job of .github/workflows/macos-release.yml (which holds no Apple secrets).
#
#   scripts/ci-release-draft.sh verify
#   scripts/ci-release-draft.sh create
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=common.sh
source scripts/common.sh
# shellcheck source=check-release-lib.sh
source scripts/check-release-lib.sh

cmd="${1:-}"
[[ -n "$cmd" ]] || die "usage: scripts/ci-release-draft.sh verify|create"

tag="${RELEASE_TAG:?RELEASE_TAG must be set}"
tag_version="$(version_of_tag "$tag")"
variant_settings release
[[ "$tag_version" == "$version" ]] ||
  die "tag $tag names version $tag_version, but apps/macos/VERSION is $version"

assets="$(release_assets "$version" "$arch_label")"
image="$(head -n 1 <<<"$assets")"
sums="$(sed -n 2p <<<"$assets")"
notes="release-notes/$version.md"

case "$cmd" in
  verify)
    [[ -f "build/$image" ]] || die "missing downloaded image apps/macos/build/$image"
    [[ -f "build/$sums" ]] || die "missing downloaded checksum apps/macos/build/$sums"
    [[ -s "$notes" ]] || die "missing release notes apps/macos/$notes"
    (cd build && shasum -a 256 -c "$sums")
    echo "ok: verified $image against $sums"
    ;;

  create)
    [[ -f "build/$image" && -f "build/$sums" ]] || die "missing release assets in apps/macos/build/"
    [[ -s "$notes" ]] || die "missing release notes apps/macos/$notes"

    # Guard against duplicate drafts on workflow retries (draft job holds contents: write,
    # so gh release view can inspect existing draft releases as well as published ones).
    if existing="$(gh release view "$tag" --repo "$release_repository" --json isDraft,assets 2>&1)"; then
      die "a release for $tag already exists ($existing); delete the stale draft or use a new version rather than creating a duplicate"
    elif [[ "$existing" != *"release not found"* && "$existing" != *"404"* ]]; then
      die "could not check whether a release for $tag already exists: $existing"
    fi

    extra_args=()
    if [[ "$version" == 0.* || "${MACOS_RELEASE_SIGNING_MODE:-}" == unsigned-alpha ]]; then
      extra_args+=(--prerelease)
    fi

    # Never mark an app release as the repository's Latest release (that stays the CLI's).
    gh release create "$tag" \
      --repo "$release_repository" \
      --draft \
      --verify-tag \
      --latest=false \
      ${extra_args[@]+"${extra_args[@]}"} \
      --title "Metabrowser for macOS $version" \
      --notes-file "$notes" \
      "build/$image" \
      "build/$sums"
    echo "ok: created draft release $tag"
    ;;

  *)
    die "unknown command '$cmd'; expected verify or create"
    ;;
esac
