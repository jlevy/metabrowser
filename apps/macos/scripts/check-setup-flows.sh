#!/usr/bin/env bash
# Manual checks of what a new user sees first, on the built development app: the first
# run without metab, an older metab and an upgrade under a running server, and a launch
# from a disk image. A person watches the screen; the script sets up each case, says
# what to look for, waits for Return between steps, and checks that no server is left.
# It exits nonzero if any check it makes itself failed.
#
#   make macos-app            # first, and `make install` at the repository root
#   scripts/check-setup-flows.sh no-metab|old-metab|disk-image
#
# Each run uses a copy of the app with its own bundle identifier and its own name, and a
# scratch HOME. The identifier keeps the development app's saved runtime, recent
# folders, and LaunchServices entry apart. The name keeps its folders apart: the app
# names them for itself (AppIdentity), under the account's home whatever HOME says, so
# a copy still named Metabrowser would read and replace the session the development app
# and a release share. Discovery still looks in the Homebrew prefixes and on the login
# shell's PATH, which a scratch HOME does not change, so the script refuses to run where
# a metab there would be found, and no-metab also where a uv there would. Nothing is
# downloaded or installed: "installing" uv or metab links the uv on PATH and this
# checkout's .venv/bin/metab into the scratch ~/.local/bin, which is all the app sees of
# a real install. The scratch folder's server log stays in
# ~/Library/Logs/Metabrowser Setup Check.
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=common.sh
source scripts/common.sh

scenario="${1:-}"
case "$scenario" in
  no-metab | old-metab | disk-image) ;;
  *) die "usage: scripts/check-setup-flows.sh no-metab|old-metab|disk-image" ;;
esac

variant_settings dev
[[ -d "$app" ]] || die "$app is missing; run make macos-app first"
checkout_metab="$(cd ../.. && pwd)/.venv/bin/metab"
[[ -x "$checkout_metab" ]] || die "$checkout_metab is missing; run make install at the repository root"
uv_path="$(command -v uv)" || die "uv is not on PATH"

check_id="io.github.jlevy.metabrowser.setupcheck"
check_name="Metabrowser Setup Check"
# Canonical, as the app opens folders, so a server's command line names this path.
work="$(cd "$(mktemp -d -t metabrowser-setup-check)" && pwd -P)"
home="$work/home"
folder="$work/notes"
copy="$work/$check_name.app"
volume="$work/volume"
mkdir -p "$home" "$folder"
printf '# Notes\n\nA folder for the setup checks.\n' >"$folder/README.md"
lsregister=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
# The copy LaunchServices registered by opening it, which cleanup unregisters.
launched=""

running_pids() {
  pgrep -f "$work/.*/Contents/MacOS/" || true
}

server_pids() {
  pgrep -f -- "metab serve $folder" || true
}

cleanup() {
  local status=$?
  stop_listed running_pids "the app"
  if [[ -n "$(server_pids)" ]]; then
    check_fail "servers left running after the app quit: $(server_pids | tr '\n' ' ')"
    stop_listed server_pids "the servers left running" 10
  fi
  # Before the image is detached, since the copy launched may be on it.
  [[ -z "$launched" ]] || "$lsregister" -u "$launched" || note "could not unregister $launched"
  [[ ! -d "$volume" ]] || detach_image "$volume"
  defaults delete "$check_id" 2>/dev/null || true  # absent when the app saved nothing
  # The saved session, in the folder named for the copy, and the recents macOS keeps,
  # named by its identifier.
  rm -rf "$HOME/Library/Application Support/$check_name"
  rm -f "$HOME/Library/Application Support/com.apple.sharedfilelist/com.apple.LSSharedFileList.ApplicationRecentDocuments/$check_id".sfl*
  rm -rf "$work"
  exit "$(check_status "$status")"
}
trap cleanup EXIT

# The PATH the app's login shell builds with the scratch HOME: the system's own
# (/etc/paths and /etc/paths.d), which the scratch HOME's empty startup files leave alone.
login_path() {
  env -i HOME="$home" USER="$USER" LOGNAME="${LOGNAME:-$USER}" SHELL="$SHELL" TERM=dumb \
    PATH=/usr/bin:/bin:/usr/sbin:/sbin "$SHELL" -l -i -c 'printf "%s\n" "$PATH"' </dev/null 2>/dev/null | tail -n 1
}

# The places outside the scratch HOME where discovery and the first-run screen look.
ambient_dirs="$(
  {
    printf '%s\n' /opt/homebrew/bin /usr/local/bin
    login_path | tr ':' '\n'
  } | grep '^/' | grep -v "^$home" | awk '!seen[$0]++'
)"
refuse_ambient "$scenario" "$ambient_dirs"

step() {
  echo
  echo "== $1"
  shift
  local line
  for line in "$@"; do echo "   $line"; done
  read -r -p "   Press Return when checked. " _
}

# A link made under a temporary name and renamed over the target, as an installer
# replaces a file: the app never sees a half-made one.
install_link() {
  ln -s "$1" "$2.new"
  mv -f "$2.new" "$2"
}

# A copy of one of the stand-ins in scripts/setup-check, the same way. Each answers the
# app's check as the metab it stands for does, which SetupCheckStandInTests holds it to.
install_stand_in() {
  cp "scripts/setup-check/$1" "$2.new"
  chmod 755 "$2.new"
  mv -f "$2.new" "$2"
}

# Prints the version a metab reports, without the checkout's description.
version_of() {
  "$1" --version | sed -n 's/^metab \([^ ]*\).*/\1/p'
}

launch() {
  local bundle="$1"
  shift
  launched="$bundle"
  open -n -F -a "$bundle" --env HOME="$home" --env METABROWSER_METAB= --env UV_TOOL_BIN_DIR= \
    --env XDG_BIN_HOME= --env XDG_DATA_HOME= "$@"
}

ditto "$app" "$copy"
plutil -replace CFBundleIdentifier -string "$check_id" "$copy/Contents/Info.plist"
# The name the app gives its folders: with Metabrowser's, the copy would restore and
# replace the session the development app and a release share.
plutil -replace CFBundleName -string "$check_name" "$copy/Contents/Info.plist"
plutil -replace CFBundleDisplayName -string "$check_name" "$copy/Contents/Info.plist"
sign - "$copy" 2>/dev/null
mkdir -p "$home/.local/bin"
current="$(version_of "$checkout_metab")"
echo "Scratch HOME: $home"
echo "Folder: $folder"
echo "This checkout's metab: $current"

case "$scenario" in
  no-metab)
    launch "$copy" "$folder"
    step "No uv and no metab" \
      "The non-modal \"Metabrowser CLI Setup\" startup prompt opens explaining that Metabrowser requires metab via uv." \
      "Check the GitHub setup instructions link, then click \"Continue Setup\"." \
      "The startup prompt closes and Settings opens on \"CLI Setup\" (5 tabs: CLI Setup, General, Folders, Plugins, Check Setup)." \
      "CLI Setup shows \"Install the metab CLI\". Check the docs.astral.sh/uv link and copyable installer in Step 1, Step 2 (uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest')," \
      "Step 3 (\"Watching for metab in:\" ~/.local/bin), the \"Using a coding agent?\" card (\"Copy Instructions for Agent\")," \
      "prominent \"Refresh\", \"Choose metab…\", and \"Places looked\" scrolling within the tab." \
      "Check that \"General\" shows session restore and external-link preview toggles, and \"Folders\" keeps Cache and Logs reachable without a runtime." \
      "No folder window opens."
    install_link "$uv_path" "$home/.local/bin/uv"
    step "uv installed (linked into the scratch ~/.local/bin)" \
      "Settings > CLI Setup still shows the required runtime and watches ~/.local/bin." \
      "Clicking Refresh stays in Settings (never re-popping the startup prompt), reports no usable metab, and opens no folder window."
    install_link "$checkout_metab" "$home/.local/bin/metab"
    step "metab installed (this checkout's, linked into the scratch ~/.local/bin)" \
      "Within a few seconds, the notes folder opens in its own window without clicking Refresh (and any open startup prompt auto-dismisses)." \
      "Settings > CLI Setup shows metab $current from ~/.local/bin and the inline \"Install or Upgrade\" section."
    ;;
  old-metab)
    install_link "$uv_path" "$home/.local/bin/uv"
    install_stand_in metab-0.12.0 "$home/.local/bin/metab"
    launch "$copy" "$folder"
    step "An older metab (a stand-in that reports 0.12.0)" \
      "The startup \"Metabrowser CLI Setup\" prompt opens naming metab 0.12.0 at ~/.local/bin/metab as older than required." \
      "Click \"Continue Setup\": Settings opens on \"CLI Setup\" with \"Update metab to ... or later\", the incompatibility notice," \
      "copyable \"uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'\", and \"Copy Instructions for Agent\"." \
      "No folder window opens."
    if [[ -n "$(server_pids)" ]]; then
      check_fail "a server started from the older metab: $(server_pids | tr '\n' ' ')"
    else
      echo "   ok: no server is running for the folder"
    fi
    install_link "$checkout_metab" "$home/.local/bin/metab"
    step "Upgraded (the stand-in replaced by this checkout's metab)" \
      "Within a few seconds, without clicking anything, the notes folder opens in its own window." \
      "Settings > CLI Setup shows metab $current."
    install_link "$checkout_metab" "$home/.local/bin/metab-checkout"
    install_stand_in metab-upgraded "$home/.local/bin/metab"
    step "Upgraded again under the running server (a wrapper that reports 1.0.0)" \
      "Within a few seconds an alert: \"metab was updated to 1.0.0\"," \
      "\"1 open folder runs a server started from metab ${current%%+*}…\"." \
      "Restart Servers reloads the folder's window on a new port; Settings > CLI Setup shows metab 1.0.0."
    ;;
  disk-image)
    install_link "$checkout_metab" "$home/.local/bin/metab"
    mkdir -p "$work/image"
    ditto "$copy" "$work/image/Metabrowser Setup Check.app"
    hdiutil create -quiet -volname "Metabrowser Setup Check" -srcfolder "$work/image" -format UDZO "$work/check.dmg"
    hdiutil attach -quiet -readonly -nobrowse -mountpoint "$volume" "$work/check.dmg"
    launch "$volume/Metabrowser Setup Check.app"
    step "Opened from a disk image" \
      "An alert: \"Move Metabrowser to Applications\", naming the disk image \"Metabrowser Setup Check\"." \
      "Show in Finder opens the Applications folder and selects the app in the image; nothing is moved." \
      "Continue dismisses it, and Don't remind me stops it for this copy's identity." \
      "If launched without metab, the startup CLI setup prompt waits until this alert is dismissed rather than overlapping it."
    ;;
esac
echo
echo "Quitting the app and checking that no server is left."
