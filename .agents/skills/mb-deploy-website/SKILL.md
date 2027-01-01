---
name: mb-deploy-website
description: >-
  Build, verify, and deploy metabrowser.dev on Render Static Sites with verified GitHub
  demos-release media and Namecheap DNS cutover. Use when deploying, updating, or
  troubleshooting the Metabrowser static website, refreshing its video manifest, or
  validating render.yaml and live headers.
---
# Deploy the Metabrowser Website

Follow [Website README](../../../website/README.md) and the
[Render deployment plan](../../../docs/project/specs/active/plan-2026-12-31-metabrowser-website-render-deploy.md)
for the end-to-end static build, media staging, Render Blueprint, and DNS workflow.

For Render-specific CLI, static-site, and custom-domain details, load the three focused
Render skills in this repository:

- [render-cli](../render-cli/SKILL.md) for
  `render blueprints validate/create/plan/approve`, `render deploys`, `render logs`, and
  `render login`.
- [render-static-sites](../render-static-sites/SKILL.md) for `runtime: static`,
  `staticPublishPath`, `Cache-Control` / security headers, and PR previews.
- [render-domains](../render-domains/SKILL.md) for `ALIAS`/`CNAME` DNS records, TLS
  verification, removing `AAAA` records, and disabling `.onrender.com` after cutover.

## Public-Repository Security Boundary

`jlevy/metabrowser` is public.
Never commit credentials, Render API keys (`rnd_...`), `~/.render/cli.yaml`, Render
internal resource IDs (`srv-...`, `tea-...`, `dep-...`, `sync-...`), deploy hook URLs,
live `.onrender.com` service hostnames, or registrar account details to Git.
`devtools/public_hygiene.py` enforces this boundary in `make verify` and CI.

## Quick Verification Checklist

1. Validate [render.yaml](../../../render.yaml) offline:
   `render blueprints validate render.yaml`
2. Build locally with verified media:
   `uv --config-file uv.toml run --frozen python -m website.fetch_media && make website WEBSITE_MEDIA=website/media`
3. Verify live preview or production headers (`200`, `no-cache` on HTML, `immutable` on
   `/assets/*`, `206 Partial Content` on `/assets/*.mp4`, security headers, `301` on
   `www.metabrowser.dev`, and `/docs/*.md` + `og-image-*.png`).
4. After publishing a new `macos-v*` release (`--draft=false --latest=false`), update
   [apps/macos/PUBLISHED_RELEASE.json](../../../apps/macos/PUBLISHED_RELEASE.json)
   (`version` and `minimum_cli`) on `main` so Render automatically rebuilds
   `metabrowser.dev` and `releases.json` with the new **Download for Mac** DMG link and
   matching CLI floor (zero edits required in `README.md`).
