#!/usr/bin/env bash
# Runs the macOS release build step inside .github/workflows/macos-release.yml.
#
# Rehearsals use make macos-release NOTARIZE=0 outside this credential-bearing path.
# This job only emits assets after Developer ID signing, notarization and stapling.
set -euo pipefail
set +x
cd "$(dirname "$0")/.."
# shellcheck source=common.sh
source scripts/common.sh

[[ "${MACOS_RELEASE_SIGNING_MODE:-}" == notarized ]] ||
  die "MACOS_RELEASE_SIGNING_MODE must be 'notarized' for a tagged release"

variant_settings release
assets="$(release_assets "$version" "$arch_label")"
image="$(head -n 1 <<<"$assets")"
sums="$(sed -n 2p <<<"$assets")"

build_notarized() {
  missing=()
  [[ -n "${MACOS_SIGN_IDENTITY:-}" ]] || missing+=(MACOS_SIGN_IDENTITY)
  [[ -n "${MACOS_CERT_P12_BASE64:-}" ]] || missing+=(MACOS_CERT_P12_BASE64)
  [[ -n "${MACOS_CERT_P12_PASSWORD:-}" ]] || missing+=(MACOS_CERT_P12_PASSWORD)
  [[ -n "${APPLE_API_KEY_P8:-}" ]] || missing+=(APPLE_API_KEY_P8)
  [[ -n "${APPLE_API_KEY_ID:-}" ]] || missing+=(APPLE_API_KEY_ID)
  if ((${#missing[@]})); then
    die "MACOS_RELEASE_SIGNING_MODE=notarized requires secrets in the macos-release environment: ${missing[*]}"
  fi

  require_release_checkout "${RELEASE_TAG:?RELEASE_TAG must be set}"
  cleanup_keychain() {
    scripts/ci-keychain.sh cleanup || true
  }
  trap cleanup_keychain EXIT

  scripts/ci-keychain.sh create
  scripts/ci-keychain.sh import

  state_dir="${CI_KEYCHAIN_DIR:-${RUNNER_TEMP:-}/metabrowser-ci-keychain}"
  export SIGN_KEYCHAIN="$state_dir/release.keychain-db"
  export SIGN_KEYCHAIN_EPHEMERAL=1
  export APPLE_API_KEY="$state_dir/AuthKey.p8"
  export SIGN_IDENTITY="$MACOS_SIGN_IDENTITY"

  # Fail fast on bad or mismatched App Store Connect API credentials (e.g., missing
  # APPLE_API_ISSUER for a team key or pending Apple agreements) before compiling Swift.
  VARIANT=release NOTARIZE=1 ONLINE="${ONLINE:-1}" scripts/release.sh
  cleanup_keychain
  trap - EXIT
}

build_notarized
[[ -f "build/$image" && -f "build/$sums" ]] ||
  die "release build did not produce expected assets build/$image and build/$sums"
(cd build && shasum -a 256 -c "$sums")

image_sha256="$(shasum -a 256 "build/$image" | cut -d' ' -f1)"
sums_sha256="$(shasum -a 256 "build/$sums" | cut -d' ' -f1)"
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  {
    echo "version=$version"
    echo "arch_label=$arch_label"
    echo "image=$image"
    echo "sums=$sums"
    echo "image_path=apps/macos/build/$image"
    echo "sums_path=apps/macos/build/$sums"
    echo "signing_mode=notarized"
    echo "image_sha256=$image_sha256"
    echo "sums_sha256=$sums_sha256"
  } >>"$GITHUB_OUTPUT"
fi
