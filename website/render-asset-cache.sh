#!/usr/bin/env bash
# Retain previously published content-hashed assets across Render static deploys so
# open browser tabs clicking a lazy-loaded clip or switching fonts mid-deploy never 404.
set -euo pipefail

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/metabrowser-website-assets"
OUT_DIR="${WEBSITE_OUTPUT:-website/dist}"
MEDIA_DIR="${WEBSITE_MEDIA:-website/media}"

mkdir -p "$CACHE_DIR" "$OUT_DIR/assets"

# 1. Age out obsolete assets (>30 days since last build) and empty dirs before restoring.
find "$CACHE_DIR" -type f -mtime +30 -delete
find "$CACHE_DIR" -mindepth 1 -type d -empty -delete

# 2. Restore previously published hashed assets before running the build.
if [ -n "$(ls -A "$CACHE_DIR")" ]; then
  cp -a "$CACHE_DIR"/. "$OUT_DIR/assets/"
fi

# 3. Build the site while retaining previously published hashed assets alongside new ones.
BUILD_ARGS=(--output "$OUT_DIR" --retain-previous)
if [ -n "$MEDIA_DIR" ] && [ -d "$MEDIA_DIR" ]; then
  BUILD_ARGS+=(--media "$MEDIA_DIR")
fi
uv --config-file uv.toml run --frozen --no-sync python -m website.build "${BUILD_ARGS[@]}" "$@"

# 4. Preserve mtimes when updating the persistent Render cache so freshly emitted files
#    carry now while untouched historical assets keep their original age and expire at 30d.
cp -a "$OUT_DIR/assets"/. "$CACHE_DIR/"
