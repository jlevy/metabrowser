#!/usr/bin/env bash
# Manages an ephemeral signing keychain and App Store Connect API key file in RUNNER_TEMP
# for CI release builds (.github/workflows/macos-release.yml), and is rehearsed with a
# throwaway self-signed identity in .github/workflows/macos-app.yml.
#
#   scripts/ci-keychain.sh create
#   scripts/ci-keychain.sh import
#   scripts/ci-keychain.sh cleanup
#
# create   creates a temporary keychain with a random password in RUNNER_TEMP, saves the
#          current user keychain search list, places the new keychain first on that list,
#          and records its state in a mode 0700 directory under RUNNER_TEMP.
# import   verifies and imports the committed Apple G2 intermediate, decodes and imports
#          MACOS_CERT_P12_BASE64 with MACOS_CERT_P12_PASSWORD into the ephemeral keychain
#          for codesign, and writes APPLE_API_KEY_P8 (when set) to a mode 0600 .p8 file.
# cleanup  deletes the ephemeral keychain, removes temporary key/state files, and restores
#          the previous user keychain search list. Safe to run in `if: always()`.
#
# Secrets are never echoed and shell tracing is disabled. Intended only for ephemeral CI
# runners discarded after the job (apps/macos/README.md, Owner Setup O4).
set -euo pipefail
set +x
cd "$(dirname "$0")/.."
# shellcheck source=common.sh
source scripts/common.sh
# shellcheck source=signing-lib.sh
source scripts/signing-lib.sh

cmd="${1:-}"
[[ -n "$cmd" ]] || die "usage: scripts/ci-keychain.sh create|import|cleanup"

state_dir="${CI_KEYCHAIN_DIR:-${RUNNER_TEMP:-}/metabrowser-ci-keychain}"
[[ -n "${RUNNER_TEMP:-}" || -n "${CI_KEYCHAIN_DIR:-}" ]] ||
  die "RUNNER_TEMP (or CI_KEYCHAIN_DIR) must be set; ci-keychain.sh runs only on ephemeral runners"

keychain_path="$state_dir/release.keychain-db"
password_file="$state_dir/keychain.password"
search_list_file="$state_dir/search-list.txt"
api_key_file="$state_dir/AuthKey.p8"

export_env() {
  local name="$1" value="$2"
  if [[ -n "${GITHUB_ENV:-}" ]]; then
    printf '%s=%s\n' "$name" "$value" >>"$GITHUB_ENV"
  fi
}

case "$cmd" in
  create)
    umask 077
    rm -rf "$state_dir"
    mkdir -p "$state_dir"
    chmod 700 "$state_dir"

    password="$(openssl rand -hex 24)"
    printf '%s\n' "$password" >"$password_file"
    chmod 600 "$password_file"

    security list-keychains -d user | parse_keychain_list >"$search_list_file"
    quietly security create-keychain -p "$password" "$keychain_path"
    # Clear lock-on-sleep and idle timeout: this ephemeral keychain lives only for one
    # discarded CI job and is deleted on EXIT / if: always(). A 15-minute idle lock would
    # expire during a slow Apple notarization wait (NOTARY_TIMEOUT=30m) and break DMG
    # signing headlessly with errSecInteractionNotAllowed.
    quietly security set-keychain-settings "$keychain_path"
    quietly security unlock-keychain -p "$password" "$keychain_path"

    existing=()
    while IFS= read -r entry; do
      [[ -n "$entry" && "$entry" != "$keychain_path" ]] && existing+=("$entry")
    done <"$search_list_file"
    quietly security list-keychains -d user -s "$keychain_path" ${existing[@]+"${existing[@]}"}

    export_env SIGN_KEYCHAIN "$keychain_path"
    export_env SIGN_KEYCHAIN_EPHEMERAL 1
    echo "ci-keychain: created ephemeral keychain at $keychain_path"
    ;;

  import)
    umask 077
    [[ -f "$keychain_path" && -f "$password_file" ]] ||
      die "ephemeral keychain not initialized; run scripts/ci-keychain.sh create first"
    [[ -n "${MACOS_CERT_P12_BASE64:-}" ]] || die "MACOS_CERT_P12_BASE64 is required"
    [[ -n "${MACOS_CERT_P12_PASSWORD:-}" ]] || die "MACOS_CERT_P12_PASSWORD is required"
    if [[ -n "${APPLE_API_KEY_P8:-}" && "$APPLE_API_KEY_P8" != *"-----BEGIN "*"PRIVATE KEY-----"* ]]; then
      die "APPLE_API_KEY_P8 must be the raw PEM contents of the App Store Connect .p8 file (not base64-encoded)"
    fi

    # Verify the committed G2 intermediate before importing it so CI never fetches it.
    [[ -f "$g2_intermediate" ]] || die "$g2_intermediate is missing"
    actual_g2="$(shasum -a 256 "$g2_intermediate" | cut -d' ' -f1)"
    [[ "$actual_g2" == "$g2_intermediate_sha256" ]] ||
      die "$g2_intermediate SHA-256 is $actual_g2, expected $g2_intermediate_sha256"

    password="$(cat "$password_file")"
    p12_file="$state_dir/identity.p12"
    trap 'rm -f "$p12_file"' EXIT

    # Base64 decode accepts both GNU (-d) and macOS BSD (-D / --decode) flags.
    if base64 --decode </dev/null >/dev/null 2>&1; then
      printf '%s' "$MACOS_CERT_P12_BASE64" | tr -d '[:space:]' | base64 --decode >"$p12_file"
    else
      printf '%s' "$MACOS_CERT_P12_BASE64" | tr -d '[:space:]' | base64 -D >"$p12_file"
    fi
    chmod 600 "$p12_file"

    quietly security import "$g2_intermediate" -k "$keychain_path" -T /usr/bin/codesign
    quietly security import "$p12_file" -k "$keychain_path" -f pkcs12 \
      -P "$MACOS_CERT_P12_PASSWORD" -T /usr/bin/codesign
    quietly security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain_path"
    rm -f "$p12_file"
    trap - EXIT

    if [[ -n "${APPLE_API_KEY_P8:-}" ]]; then
      printf '%s\n' "$APPLE_API_KEY_P8" >"$api_key_file"
      chmod 600 "$api_key_file"
      export_env APPLE_API_KEY "$api_key_file"
      echo "ci-keychain: wrote App Store Connect API key to $api_key_file"
    fi

    echo "ci-keychain: imported signing identity and G2 intermediate into $keychain_path"
    ;;

  cleanup)
    if [[ -f "$keychain_path" ]]; then
      security delete-keychain "$keychain_path" >/dev/null 2>&1 || true
    fi
    if [[ -f "$search_list_file" ]]; then
      restore=()
      while IFS= read -r entry; do
        [[ -n "$entry" && "$entry" != "$keychain_path" ]] && restore+=("$entry")
      done <"$search_list_file"
      if ((${#restore[@]})); then
        security list-keychains -d user -s "${restore[@]}" >/dev/null 2>&1 || true
      fi
    fi
    rm -rf "$state_dir"
    echo "ci-keychain: cleaned up ephemeral keychain and temporary key files"
    ;;

  *)
    die "unknown command '$cmd'; expected create, import, or cleanup"
    ;;
esac
