#!/usr/bin/env bash
set -euo pipefail

folder="${1:?Provide Chrome staging directory}"
evidence="${2:?Provide evidence destination}"
version=158.0.8127.88
package_version="$version-1"
sha=a656b2db00a8cb7f13a1d754f6aad91f84014906452c6dfb7f3ead93035da03b
url="https://dl.google.com/linux/chrome/deb/pool/main/g/google-chrome-stable/google-chrome-stable_${package_version}_amd64.deb"
archive="$folder/chrome-stable.deb"
mkdir -p "$folder" "$evidence"

existing=$(type -P google-chrome || true)
if [[ -n "$existing" ]]; then
  "$existing" --version > "$evidence/chrome-runner-version.txt"
fi
if [[ -f "$evidence/chrome-runner-version.txt" ]] &&
  grep -Eq '^Google Chrome 158\.0\.8127\.88[[:space:]]*$' "$evidence/chrome-runner-version.txt"; then
  browser="$existing"
  printf 'source=runner-image\nversion=%s\n' "$version" > "$evidence/chrome-source.txt"
else
  # Install the original stable package in its standard runner path. Keep the
  # browser sandbox and the package's normal permissions and integration.
  curl -fSs --proto '=https' --max-time 90 --retry 2 "$url" -o "$archive"
  printf '%s  %s\n' "$sha" "$archive" | sha256sum --check
  test "$(dpkg-deb --field "$archive" Package)" = google-chrome-stable
  test "$(dpkg-deb --field "$archive" Version)" = "$package_version"
  test "$(dpkg-deb --field "$archive" Architecture)" = amd64
  sudo dpkg --install "$archive"
  browser=$(type -P google-chrome)
  printf 'source=official-stable-deb\nversion=%s\npackage_url=%s\narchive_sha256=%s\n' \
    "$version" "$url" "$sha" > "$evidence/chrome-source.txt"
fi
"$browser" --version | tee "$evidence/chrome-version.txt" | grep -E '^Google Chrome 158\.0\.8127\.88[[:space:]]*$'
sha256sum "$(readlink -f "$browser")" /opt/google/chrome/chrome > "$evidence/chrome-executable.sha256"
printf '%s\n' "$browser" > "$folder/browser.path"
