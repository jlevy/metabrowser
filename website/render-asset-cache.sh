#!/usr/bin/env bash
# Retain previously published content-hashed assets across Render static deploys so
# open browser tabs clicking a lazy-loaded clip or switching fonts mid-deploy never 404.
set -euo pipefail

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/metabrowser-website-assets"
OUT_DIR="${WEBSITE_OUTPUT:-website/dist}"
MEDIA_DIR="${WEBSITE_MEDIA:-website/media}"

mkdir -p "$CACHE_DIR" "$OUT_DIR/assets"

# 1. Restore previously published hashed assets before running the build.
if [ -d "$CACHE_DIR" ]; then
  cp -a "$CACHE_DIR"/. "$OUT_DIR/assets/" 2>/dev/null || true
fi

# 2. Build the site while retaining previously published hashed assets alongside new ones.
uv --config-file uv.toml run --frozen --no-sync python -m website.build \
  --output "$OUT_DIR" \
  --media "$MEDIA_DIR" \
  --retain-previous

# 3. Refresh the persistent Render build cache without preserving old mtimes so freshly
#    published assets stay alive and unreferenced assets age out after 30 days.
cp -R "$OUT_DIR/assets"/. "$CACHE_DIR/"
find "$CACHE_DIR" -type f -mtime +30 -delete
