#!/bin/bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "$NOTARIZE" = 0
test "$SIGN_IDENTITY" = -
for name in SIGN_KEYCHAIN APPLE_KEYCHAIN_PROFILE APPLE_API_KEY APPLE_API_KEY_ID APPLE_API_ISSUER; do
  test -z "${!name:-}" || { echo "Unexpected release credential configuration: $name" >&2; exit 1; }
done
unset GH_TOKEN GITHUB_TOKEN PYTHONPATH PYTHONHOME
evidence="$NATIVE_FINAL/evidence"
cd "$NATIVE_FINAL/native"
native=$(jq -er .native_commit "$evidence/product-pins.json")
test "$(git rev-parse HEAD)" = "$native"
test -z "$(git status --porcelain)"
test "$(cat apps/macos/VERSION)" = 0.1.0
test "$(cat "$evidence/cli-version.txt")" = 'metab 0.17.0.dev340+64f7afb'
uv --config-file uv.toml run --no-project --python "$GITHUB_WORKSPACE/.review-wheel-env/bin/python" --offline python -m devtools.check_app_contract accepts "$FINAL_METAB" > "$evidence/runtime-contract.txt"
make macos-release NOTARIZE=0 SIGN_IDENTITY=- ARCHES=arm64 2>&1 | tee "$evidence/rehearsal.log"
cd apps/macos
source scripts/common.sh
variant_settings release
EXPECTED_ARCHES=arm64 EXPECTED_VERSION=0.1.0 EXPECTED_COMMIT="$native" scripts/check-dmg.sh "$dmg" 2>&1 | tee "$evidence/release-image-check.txt"
codesign -dv --verbose=4 "$dmg" > "$evidence/image-signature.txt" 2>&1
grep -q '^Signature=adhoc$' "$evidence/image-signature.txt"
if grep -q '^Authority=' "$evidence/image-signature.txt"; then exit 1; fi
image="Metabrowser-0.1.0-arm64-AD-HOC-REVIEW.dmg"
cp "$dmg" "$evidence/$image"
cmp "$dmg" "$evidence/$image"
mount="$NATIVE_FINAL/mount"
mkdir "$mount"
hdiutil attach -readonly -nobrowse -noautoopen -mountpoint "$mount" "$evidence/$image"
trap 'detach_image "$mount"' EXIT
app="$NATIVE_FINAL/application/Metabrowser.app"
ditto "$mount/Metabrowser.app" "$app"
diff -qr "$mount/Metabrowser.app" "$app"
detach_image "$mount"
trap - EXIT
plist="$app/Contents/Info.plist"
test "$(plutil -extract CFBundleShortVersionString raw -o - "$plist")" = 0.1.0
test "$(plutil -extract CFBundleIdentifier raw -o - "$plist")" = io.github.jlevy.metabrowser
test "$(plutil -extract MetabrowserMinimumMetab raw -o - "$plist")" = 0.17.0
test "$(plutil -extract MetabrowserBuildVariant raw -o - "$plist")" = release
test "$(plutil -extract MetabrowserSourceCommit raw -o - "$plist")" = "$native"
codesign --verify --deep --strict "$app"
zip=Metabrowser-0.1.0-arm64-AD-HOC-REVIEW.app.zip
ditto -c -k --keepParent "$app" "$evidence/$zip"
shasum -a 256 "$app/Contents/MacOS/Metabrowser" > "$evidence/executable.sha256"
(cd "$evidence" && shasum -a 256 "$image" "$zip" > package.sha256)
jq -n --arg source "$native" --arg tree "$(git rev-parse HEAD^{tree})" --arg image "$image" --arg app "$zip" --arg cli "$(cat "$evidence/cli-version.txt")" \
  '{schema:"native-package-rehearsal/v1",source:$source,tree:$tree,version:"0.1.0",runtime:$cli,image:$image,app:$app,signature:"ad hoc",notarized:false,published:false,release_approved:false}' > "$evidence/package.json"
