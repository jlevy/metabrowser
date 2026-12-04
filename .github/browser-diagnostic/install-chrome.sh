#!/usr/bin/env bash
set -euo pipefail

folder="${1:?Provide Chrome destination}"
evidence="${2:?Provide evidence destination}"
version=158.0.8127.88
revision=1727472
sha=59e3b43f8b3aaa292238fbdcfb36a93127debd53e212510dcdc2cc8812b4b57e
generation=1795320956174850
url="https://storage.googleapis.com/chrome-for-testing-public/$version/linux64/chrome-linux64.zip"
archive="$folder/chrome-linux64.zip"
mkdir -p "$folder" "$evidence"

curl -fSs --proto '=https' --max-time 20 --retry 2 \
  "https://googlechromelabs.github.io/chrome-for-testing/$version.json" > "$evidence/chrome-vendor.json"
jq -e --arg version "$version" --arg revision "$revision" --arg url "$url" '
  .version == $version and .revision == $revision and
  ([.downloads.chrome[] | select(.platform == "linux64") | .url] == [$url])
' "$evidence/chrome-vendor.json" >/dev/null
curl -fSs --proto '=https' --max-time 90 --retry 2 "$url?generation=$generation" -o "$archive"
printf '%s  %s\n' "$sha" "$archive" | sha256sum --check
printf 'version=%s\nrevision=%s\ngeneration=%s\narchive_sha256=%s\n' \
  "$version" "$revision" "$generation" "$sha" > "$evidence/chrome-source.txt"
unzip -q "$archive" -d "$folder"
chrome="$folder/chrome-linux64/chrome"
test -x "$chrome"
"$chrome" --version | tee "$evidence/chrome-version.txt" | grep -F "$version"
sha256sum "$chrome" > "$evidence/chrome-executable.sha256"
