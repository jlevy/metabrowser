# Shared by the scripts in this folder, and sourced, never run: the two variants, the
# version, the build number, and small helpers. Each script first changes to apps/macos.
# shellcheck shell=bash

# Apple's tools first. A shim earlier on PATH, such as a Python `xattr` installed as a
# tool, must not change what a release runs, or break it.
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

# Repository-relative paths of shared license and notice files shipped in the app bundle.
app_license_files=(LICENSE NOTICE.md)
app_glyph_license="src/metabrowser/static/source-kind-glyphs.license.txt"
app_font_directory="apps/macos/Resources/Fonts"
app_font_files=(SourceSans3-Regular.otf SourceSans3-Semibold.otf SourceSans3-OFL.txt)

die() {
  echo "error: $*" >&2
  exit 1
}

note() {
  echo "note: $*" >&2
}

# Runs "$@" with its output held back, and stops with that output if it fails, so a
# chatty tool stays quiet without hiding why it failed.
quietly() {
  local output
  output="$("$@" 2>&1)" || die "$1 failed: $output"
}

# The tag workflows fetch all tags while checking out the immutable push SHA.
# Recheck at signing and drafting, even when an earlier job already checked the tag.
require_release_checkout() {
  local tag="$1" checkout target
  [[ "${MACOS_RELEASE_SIGNING_MODE:-}" == notarized ]] ||
    die "MACOS_RELEASE_SIGNING_MODE must be 'notarized' for a tagged release"
  [[ "$tag" == "macos-v$(read_version)" && "${GITHUB_REF:-}" == "refs/tags/$tag" ]] ||
    die "release tag does not match the push event and apps/macos/VERSION"
  checkout="$(git rev-parse --verify HEAD)" || die "cannot resolve checked-out commit"
  [[ "$checkout" == "${GITHUB_SHA:-}" ]] || die "release checkout differs from the push commit"
  target="$(git rev-parse --verify "refs/tags/$tag^{commit}")" || die "missing tag $tag"
  [[ "$target" == "$checkout" ]] || die "$tag resolves to $target, expected $checkout"
}

# The variant decides the bundle's identity. Two copies with one bundle identifier share
# user defaults, privacy (TCC) grants, and LaunchServices registration, and a URL scheme
# claimed twice has no defined target, so a development build never takes the release
# identity. Every local build is dev, with the canary (gold-rimmed) icon; only the
# release targets build release, the identity and published icon of official builds.
# Both are named Metabrowser, so each builds into a folder of its own, and their images
# and artifacts keep the variant in their file names:
#
#   release  build/release/Metabrowser.app, io.github.jlevy.metabrowser,
#            Resources/AppIcon.icns, build/Metabrowser-VERSION-ARCH.dmg
#   dev      build/dev/Metabrowser.app, io.github.jlevy.metabrowser.dev,
#            Resources/AppIcon-Dev.icns, build/Metabrowser-Dev-VERSION-ARCH.dmg, and
#            every URL scheme the property list declares with a -dev suffix
#
# Sets variant, product, bundle_id, icon_source, scheme_suffix, artifact_label, version,
# arches, arch_label, app, and dmg. ARCHES is read here and nowhere else, so the slices
# a build makes and the image name a release expects come from one normalized value.
variant_settings() {
  variant_identity "$1"
  artifact_label="$(artifact_label_of_variant "$variant")"
  version="$(read_version)" || exit 1
  arches="$(normalize_arches "${ARCHES:-$default_arches}" ARCHES)" || exit 1
  arch_label="$(arch_label_for "$arches")" || exit 1
  app="build/$variant/$product.app"
  dmg="$(dmg_path "$variant" "$version" "$arch_label")"
}

# The part of a variant that no environment variable changes: sets variant, product,
# bundle_id, icon_source, and scheme_suffix. The checks of a finished image read a
# variant's identity through this, so they do not depend on ARCHES.
variant_identity() {
  variant="$1"
  product="Metabrowser"
  case "$variant" in
    release)
      bundle_id="io.github.jlevy.metabrowser"
      icon_source="Resources/AppIcon.icns"
      scheme_suffix=""
      ;;
    dev)
      bundle_id="io.github.jlevy.metabrowser.dev"
      icon_source="Resources/AppIcon-Dev.icns"
      scheme_suffix="-dev"
      ;;
    *) die "VARIANT must be release or dev, not '$variant'" ;;
  esac
}

# The start of a variant's image and artifact names: Metabrowser, or Metabrowser-Dev.
artifact_label_of_variant() {
  case "$1" in
    release) echo Metabrowser ;;
    dev) echo Metabrowser-Dev ;;
    *) die "VARIANT must be release or dev, not '$1'" ;;
  esac
}

# Prints the variant whose bundle identifier is $1, or nothing.
variant_of_bundle_id() {
  local candidate
  for candidate in release dev; do
    (variant_identity "$candidate" && [[ "$bundle_id" == "$1" ]]) && echo "$candidate"
  done
  return 0
}

# Prints the icon a variant ships.
icon_of_variant() {
  (variant_identity "$1" && echo "$icon_source")
}

# Gives each URL scheme in CFBundleURLTypes a suffix and each type the bundle's
# identifier as its name. The property list declares no scheme yet; when one arrives,
# the dev variant claims metabrowser-dev, say, and never the release scheme.
suffix_url_schemes() {
  local plist="$1" suffix="$2" id="$3" type=0 index scheme
  while /usr/libexec/PlistBuddy -c "Print :CFBundleURLTypes:$type" "$plist" >/dev/null 2>&1; do
    index=0
    while scheme="$(/usr/libexec/PlistBuddy -c "Print :CFBundleURLTypes:$type:CFBundleURLSchemes:$index" "$plist" 2>/dev/null)"; do
      /usr/libexec/PlistBuddy -c "Set :CFBundleURLTypes:$type:CFBundleURLSchemes:$index $scheme$suffix" "$plist"
      index=$((index + 1))
    done
    plutil -replace "CFBundleURLTypes.$type.CFBundleURLName" -string "$id" "$plist"
    type=$((type + 1))
  done
}

# The one place the version is set: the VERSION file. A release tag is macos-v<VERSION>.
read_version() {
  local value
  value="$(tr -d '[:space:]' <VERSION)"
  [[ "$value" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "VERSION must be MAJOR.MINOR.PATCH, not '$value'"
  echo "$value"
}

# CFBundleVersion: the commit count of HEAD, which only grows along one branch. A shallow
# clone would count only the commits it fetched, so it is refused unless BUILD is set.
build_number() {
  if [[ -n "${BUILD:-}" ]]; then
    [[ "$BUILD" =~ ^[0-9]+$ ]] || die "BUILD must be a positive integer, not '$BUILD'"
    echo "$BUILD"
    return
  fi
  [[ "$(git rev-parse --is-shallow-repository 2>/dev/null)" != true ]] ||
    die "this clone is shallow, so its commit count is not the build number; fetch the full history or set BUILD"
  git rev-list --count HEAD 2>/dev/null || die "no Git history to count; set BUILD"
}

# The architectures a build can have, in the one order they are written in, and the
# architecture a build has when ARCHES does not say: arm64, the one the app is built,
# tested, and released for (tests/test_installation_requirements.py reads it here).
supported_arches="arm64 x86_64"
default_arches="arm64"

# Prints the architectures "$1" names, separated by any whitespace, as one line: each
# once, in supported_arches' order, with single spaces. Stops when it names none, or one
# that is not supported; "$2" says whose list it is (ARCHES, or a file's slices). Every
# reader of an architecture list goes through this, so "arm64 ", "arm64 arm64", and
# "x86_64 arm64" mean one thing to the build, the image's name, and the checks. The
# function's body is a subshell, so turning globbing off stays inside it.
normalize_arches() (
  set -f
  what="${2:-the architecture list}"
  result=""
  # shellcheck disable=SC2086  # split on whitespace, which is the list's format
  set -- $1
  (($#)) || die "$what names no architecture; supported: $supported_arches"
  for token in "$@"; do
    case " $supported_arches " in
      *" $token "*) ;;
      *) die "$what names '$token', which is not a supported architecture; supported: $supported_arches" ;;
    esac
  done
  for known in $supported_arches; do
    case " $* " in
      *" $known "*) result="$result${result:+ }$known" ;;
    esac
  done
  echo "$result"
)

# "arm64" or "x86_64", or "universal" when several architectures are merged, for the
# architecture list "$1", normalized or not.
arch_label_for() {
  local list
  list="$(normalize_arches "$1" "${2:-the architecture list}")" || exit 1
  case "$list" in
    *" "*) echo universal ;;
    *) echo "$list" ;;
  esac
}

# The architectures of the Mach-O file "$1", normalized, as lipo reads them.
slices_of() {
  local found
  found="$(lipo -archs "$1" 2>&1)" || die "lipo could not read the architectures of $1: $found"
  normalize_arches "$found" "$1's slices"
}

# Stops unless the Mach-O file "$1" has exactly the architectures "$2" asks for, so a
# build that made other slices than it was asked for never reaches an image whose name
# was predicted from the request.
require_slices() {
  local file="$1" wanted built
  wanted="$(normalize_arches "$2" "the architectures asked for")" || exit 1
  built="$(slices_of "$file")" || exit 1
  [[ "$built" == "$wanted" ]] ||
    die "$file has the slices '$built', but '$wanted' was asked for (ARCHES)"
}

# A variant's image: dmg_path VARIANT VERSION ARCH_LABEL.
dmg_path() {
  echo "build/$(artifact_label_of_variant "$1")-$2-$3.dmg"
}

# Changes to the native package and the shared licenses that ship with it.
app_build_input_status() {
  git status --porcelain --untracked-files=all -- . "${app_license_files[@]/#/../../}" "../../$app_glyph_license"
}

# The build's full HEAD ID with -dirty when any bundle input has uncommitted changes.
# Prints nothing outside a Git checkout. The release check compares the full ID with the
# tag's (gatekeeper-lib.sh). The About box displays its short form.
source_commit() {
  local commit changes
  commit="$(git rev-parse HEAD 2>/dev/null)" || return 0
  changes="$(app_build_input_status 2>&1)" || die "git status failed: $changes"
  if [[ -n "$changes" ]]; then
    echo "$commit-dirty"
  else
    echo "$commit"
  fi
}

# The release keychain: the one keychain that holds the Developer ID identity and the
# notary profile, and that stays locked except during a release the owner started. It
# is SIGN_KEYCHAIN, by default the file that the first owner step creates (README.md,
# Building a Release). Developer ID signing and a keychain profile use only this
# keychain, so nothing signs with a copy of the identity left in another one.
release_keychain() {
  echo "${SIGN_KEYCHAIN:-$HOME/Library/Keychains/metabrowser-release.keychain-db}"
}

# Signs a bundle or disk image: ad hoc ("-") without a timestamp, or with the given
# identity, of any kind, found only in the release keychain, and a secure timestamp.
# `codesign --keychain` looks for the identity in that keychain alone and still builds
# the certificate chain from the user's search list (man codesign). Extra arguments go
# to codesign.
sign() {
  local identity="$1" target="$2"
  shift 2
  if [[ "$identity" == "-" ]]; then
    codesign --force --sign - --timestamp=none "$@" "$target"
  else
    codesign --force --sign "$identity" --keychain "$(release_keychain)" --timestamp "$@" "$target"
  fi
}

# Stops unless codesign reads the target's signature and finds no entitlements in it.
# A failed read is an error, never a clean result: tested inside an `if`, a failing
# `codesign | grep` pipeline is indistinguishable from one that found nothing.
require_no_entitlements() {
  local target="$1" output
  if ! output="$(codesign -d --entitlements - --xml "$target" 2>&1)"; then
    die "could not read the entitlements of $target: $output"
  fi
  if [[ "$output" == *"<key>"* ]]; then
    die "$target has entitlements; add one only for a verified need, and document it in scripts/build-app.sh"
  fi
}

# The oldest macOS the app runs on: LSMinimumSystemVersion in Resources/Info.plist, the
# release Package.swift deploys to (scripts/test-scripts.sh checks that they agree).
app_minimum_macos() {
  /usr/libexec/PlistBuddy -c "Print :LSMinimumSystemVersion" Resources/Info.plist 2>/dev/null ||
    die "Resources/Info.plist sets no LSMinimumSystemVersion"
}

# Homebrew's name for the macOS release $1, the form a cask's `depends_on macos:` takes
# for its minimum (MacOSVersion::RELEASES in Homebrew). Homebrew names major releases
# only. Add a release here when the app's minimum moves to it.
homebrew_macos_name() {
  case "$1" in
    26 | 26.0) echo tahoe ;;
    *) return 1 ;;
  esac
}

# Writes the Homebrew cask for the release image $1 to $2 from packaging/: the version $3,
# the image's checksum, and its architecture label $4 (arm64, x86_64, or universal), so
# the cask downloads the image it was checksummed from. A universal image declares no
# architecture. Then checks that the cask's URL names that image and carries its checksum,
# and that it requires the macOS the app does, so Homebrew installs it only where it runs.
write_cask() {
  local dmg="$1" cask="$2" version="$3" label="$4" sha256 url minimum release
  sha256="$(cut -d' ' -f1 "$dmg.sha256")"
  local -a arch_rule
  case "$label" in
    arm64 | x86_64) arch_rule=(-e "s/{{ARCH_SYMBOL}}/:$label/") ;;
    universal) arch_rule=(-e '/{{ARCH_SYMBOL}}/d') ;;
    *) die "no cask for the architecture label '$label'; it must be arm64, x86_64, or universal" ;;
  esac
  # The template's leading comment is about the template, so the cask drops it.
  sed -e '1,/^cask /{/^#/d;}' "${arch_rule[@]}" -e "s/{{VERSION}}/$version/" -e "s/{{SHA256}}/$sha256/" \
    -e "s/{{ARCH}}/$label/" packaging/metabrowser-app.rb.template >"$cask"
  url="$(sed -n 's/^ *url "\(.*\)"$/\1/p' "$cask")"
  url="${url//\#\{version\}/$version}"
  [[ "${url##*/}" == "$(basename "$dmg")" ]] || die "$cask downloads ${url##*/}, not $(basename "$dmg")"
  grep -qx "  sha256 \"$sha256\"" "$cask" || die "$cask does not carry the checksum of $(basename "$dmg")"
  minimum="$(app_minimum_macos)" || exit 1
  release="$(homebrew_macos_name "$minimum")" ||
    die "homebrew_macos_name knows no name for macOS $minimum, the app's minimum; add Homebrew's"
  grep -qx "  depends_on macos: :$release" "$cask" ||
    die "$cask does not require macOS $minimum (:$release), the app's minimum; correct packaging/metabrowser-app.rb.template"
  ! grep -q '{{' "$cask" || die "$cask has an unfilled placeholder"
}

# Whether the target carries a Developer ID Application signature, the only kind the
# notary service accepts. The output is read whole: piped into `grep -q`, which stops at
# the Authority line, codesign's later lines would meet a closed pipe, and under
# pipefail that SIGPIPE would read as "not signed".
is_developer_id_signed() {
  local details
  details="$(codesign -dvv "$1" 2>&1)" || return 1
  [[ $'\n'"$details" == *$'\n'"Authority=Developer ID Application:"* ]]
}

# Writes NAME.sha256 beside the file, naming the file without its directory, so
# `shasum -a 256 -c NAME.sha256` works wherever both are downloaded.
write_checksum() {
  (cd "$(dirname "$1")" && shasum -a 256 "$(basename "$1")" >"$(basename "$1").sha256")
}

# A new folder for output that a rerun recreates, named for "$1". Both BSD and GNU
# mktemp take this form, so the scripts' tests run on Linux too.
scratch_dir() {
  mktemp -d "${TMPDIR:-/tmp}/$1.XXXXXX"
}

# The Unix time of a date as openssl prints one ("Sep 17 00:00:00 2031 GMT"), with BSD
# date on macOS and GNU date elsewhere.
epoch_of_date() {
  if [[ "$(uname -s)" == Darwin ]]; then
    date -u -j -f '%b %d %T %Y %Z' "$1" +%s
  else
    date -u -d "$1" +%s
  fi
}

# Stops the process "$1" and every process under it. Each is stopped before its
# children are listed, so it starts no more, and killed after them. A child left running
# would keep the caller waiting on a `$(…)` capture until it closed its output.
stop_process_tree() {
  local child
  kill -STOP "$1" 2>/dev/null || return 0
  for child in $(pgrep -P "$1" 2>/dev/null || true); do
    stop_process_tree "$child"
  done
  kill -KILL "$1" 2>/dev/null || true
}

# Runs "$@" (after the first argument, a number of seconds) and returns its status, or
# stops it and every process it started, and returns 124, once it has run that long: for
# a call that could wait on the network, or on a prompt, forever. macOS has no
# timeout(1).
bounded() {
  local seconds="$1" pid tenths=0
  shift
  "$@" &
  pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if ((tenths >= seconds * 10)); then
      stop_process_tree "$pid"
      wait "$pid" 2>/dev/null || true
      echo "stopped after $seconds s: $1" >&2
      return 124
    fi
    command sleep 0.1
    tenths=$((tenths + 1))
  done
  wait "$pid"
}

# A Unix time as a UTC date ("2026-11-17 09:00:00 UTC"), with BSD or GNU date.
date_of_epoch() {
  if [[ "$(uname -s)" == Darwin ]]; then
    date -u -r "$1" '+%Y-%m-%d %H:%M:%S UTC'
  else
    date -u -d "@$1" '+%Y-%m-%d %H:%M:%S UTC'
  fi
}

# Whether the metab release the app requires is on PyPI: MetabRequirement.isReleased in
# Sources/ShellCore/Setup/MetabVersion.swift, which the commit that publishes the floor
# sets. Until it is, no downloader's installed metab meets the app's floor, so an
# official release waits for it. Stops when the declaration is no longer the one read.
metab_floor_released() {
  local line
  line="$(grep -E '^ *public static let isReleased = (true|false)$' Sources/ShellCore/Setup/MetabVersion.swift)" ||
    die "Sources/ShellCore/Setup/MetabVersion.swift no longer declares MetabRequirement.isReleased as scripts/common.sh reads it"
  [[ "$line" == *true ]]
}

# The files a release of version "$1" for the architecture label "$2" publishes, one per
# line: the image and its checksum. scripts/release.sh names them for the owner to
# attach, and scripts/check-release.sh downloads and checks exactly these.
release_assets() {
  local image
  image="$(basename "$(dmg_path release "$1" "$2")")"
  printf '%s\n' "$image" "$image.sha256"
}

# Detaches a mounted image, retrying while Spotlight or Finder still holds it.
detach_image() {
  local tries=0
  until hdiutil detach -quiet "$1"; do
    tries=$((tries + 1))
    if ((tries >= 5)); then
      hdiutil detach -quiet -force "$1"
      return
    fi
    sleep 1
  done
}

# ── Manual checks ────────────────────────────────────────────
# A check script records each failed check with check_fail and keeps going, so its
# cleanup still runs, then exits with check_status, which is nonzero if any check failed.
check_failures=0

check_fail() {
  echo "FAIL: $*" >&2
  check_failures=$((check_failures + 1))
}

# The status to exit with, given the one the script was exiting with: that one if it is
# not zero, else 1 if a check failed, else 0.
check_status() {
  if (($1 != 0)); then
    echo "$1"
  elif ((check_failures > 0)); then
    echo 1
  else
    echo 0
  fi
}

# Stops the processes that the command "$1" lists, one pid per line: SIGTERM, then up to
# "$3" half-second waits (default 30), then SIGKILL. Needing SIGKILL, and anything it
# leaves, is a failed check; "$2" names the processes in the message.
stop_listed() {
  local list="$1" what="$2" tries="${3:-30}" waits pid
  [[ -n "$($list)" ]] || return 0
  waits="$tries"
  for pid in $($list); do kill -TERM "$pid" 2>/dev/null || true; done
  while [[ -n "$($list)" ]] && ((tries > 0)); do
    sleep 0.5
    tries=$((tries - 1))
  done
  [[ -n "$($list)" ]] || return 0
  check_fail "$what did not stop within $((waits / 2)) s of SIGTERM, killing: $($list | tr '\n' ' ')"
  for pid in $($list); do kill -KILL "$pid" 2>/dev/null || true; done
  sleep 0.5
  [[ -z "$($list)" ]] || check_fail "$what still running after SIGKILL: $($list | tr '\n' ' ')"
}

# Stops a setup check where the app would find a metab, a uv (for no-metab), or a gh (for
# no-gh, old-gh, and logged-out-gh) in one of the directories "$2" lists, one per line.
# Each line is one directory, however it is spelled: spaces and glob characters are part
# of its name.
refuse_ambient() {
  local scenario="$1" dir
  while IFS= read -r dir; do
    [[ -n "$dir" ]] || continue
    [[ ! -e "$dir/metab" ]] || die "$dir/metab would be found before the scratch HOME's; these checks need a Mac without it"
    if [[ "$scenario" == no-metab && -e "$dir/uv" ]]; then
      die "$dir/uv would be found, so no-metab could not start without uv; run it on a Mac without uv outside ~/.local/bin, or run old-metab"
    fi
    if [[ "$scenario" == no-gh || "$scenario" == old-gh || "$scenario" == logged-out-gh ]] && [[ -e "$dir/gh" ]]; then
      die "$dir/gh would be found before the scratch HOME's; $scenario needs a Mac without gh outside ~/.local/bin"
    fi
  done <<<"$2"
}
