#!/usr/bin/env bash
# Runs the macOS release build step inside .github/workflows/macos-release.yml.
#
# Controlled explicitly by MACOS_RELEASE_SIGNING_MODE (never inferred, never falls back):
#   unsigned-alpha  stubbed signing/notarization: builds the release DMG with an ad hoc
#                   signature (NOTARIZE=0) to test the release pipeline end to end before
#                   Apple Developer secrets are configured in the macos-release environment.
#   notarized       full release: imports the CI Developer ID certificate and App Store
#                   Connect API key via scripts/ci-keychain.sh, runs scripts/release.sh
#                   with NOTARIZE=1, and removes the ephemeral keychain and key on exit.
#
# Writes version, arch_label, image, sums, image_path, sums_path, and signing_mode to
# GITHUB_OUTPUT when set.
set -euo pipefail
set +x
cd "$(dirname "$0")/.."
# shellcheck source=common.sh
source scripts/common.sh

mode="${MACOS_RELEASE_SIGNING_MODE:-}"
case "$mode" in
  unsigned-alpha | notarized) ;;
  *)
    die "MACOS_RELEASE_SIGNING_MODE must be 'unsigned-alpha' or 'notarized', not '${mode}'"
    ;;
esac

variant_settings release
assets="$(release_assets "$version" "$arch_label")"
image="$(head -n 1 <<<"$assets")"
sums="$(sed -n 2p <<<"$assets")"

if [[ "$mode" == notarized ]]; then
  missing=()
  [[ -n "${MACOS_SIGN_IDENTITY:-}" ]] || missing+=(MACOS_SIGN_IDENTITY)
  [[ -n "${MACOS_CERT_P12_BASE64:-}" ]] || missing+=(MACOS_CERT_P12_BASE64)
  [[ -n "${MACOS_CERT_P12_PASSWORD:-}" ]] || missing+=(MACOS_CERT_P12_PASSWORD)
  [[ -n "${APPLE_API_KEY_P8:-}" ]] || missing+=(APPLE_API_KEY_P8)
  [[ -n "${APPLE_API_KEY_ID:-}" ]] || missing+=(APPLE_API_KEY_ID)
  if ((${#missing[@]})); then
    die "MACOS_RELEASE_SIGNING_MODE=notarized requires secrets in the macos-release environment: ${missing[*]}"
  fi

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
else
  echo "note: signing and notarization are STUBBED (MACOS_RELEASE_SIGNING_MODE=unsigned-alpha)"
  echo "note: running scripts/release.sh with NOTARIZE=0 (ad hoc signature, not notarized)"
  if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    {
      echo "### macOS Release Signing Status"
      echo
      echo "**Mode:** \`unsigned-alpha\` (Developer ID signing and Apple notarization are stubbed for this alpha build)."
      echo
      echo "To enable signed, notarized releases in the next minor release, configure the \`macos-release\` environment secrets and set \`MACOS_RELEASE_SIGNING_MODE: notarized\` in \`.github/workflows/macos-release.yml\`."
    } >>"$GITHUB_STEP_SUMMARY"
  fi
  VARIANT=release NOTARIZE=0 scripts/release.sh
fi

[[ -f "build/$image" && -f "build/$sums" ]] ||
  die "release build did not produce expected assets build/$image and build/$sums"
(cd build && shasum -a 256 -c "$sums")

if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  {
    echo "version=$version"
    echo "arch_label=$arch_label"
    echo "image=$image"
    echo "sums=$sums"
    echo "image_path=apps/macos/build/$image"
    echo "sums_path=apps/macos/build/$sums"
    echo "signing_mode=$mode"
  } >>"$GITHUB_OUTPUT"
fi
