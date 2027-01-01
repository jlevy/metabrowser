# Feature: Metabrowser Website Render Deployment and DNS Cutover

**Date:** 2026-12-31

**Author:** Maintainer and agents

**Status:** Active (`metabrowser.dev` live on Render; paired release and version-pin
automation tracked under epic `mb-gzco`: `mb-jx27`, `mb-t6eb`, `mb-mcti`, `mb-2zwk`)

## Overview

Deploy the static `metabrowser.dev` site from `main` to a Render Static Site using
GitHub, Render, and Namecheap BasicDNS alone, with zero AWS infrastructure.
Reviewed looping MP4 clips stay out of Git by publishing content-hashed binaries to the
existing GitHub `demos` release and fetching them during the Render build against a
checked-in SHA-256 manifest.

## Goals

- **GitHub + Render + Namecheap only:** Serve `https://metabrowser.dev` (with
  `www.metabrowser.dev` 301-redirecting to the apex) using Namecheap BasicDNS directly,
  avoiding AWS Route53 and IAM overhead.

- **Same-origin CDN video delivery without Git bloat:** Host all 7 short feature loops
  and `walkthrough.mp4` (~24 MB total) on the GitHub `demos` release, verify byte sizes
  and SHA-256 digests in the Render build, cache downloads in Render’s persistent build
  cache, and publish them under `/assets/*.mp4` with HTTP/2, `206 Partial Content` range
  seeking, and immutable caching.

- **Production-hardened Render Blueprint:** Apply Render static-site best practices,
  including `uv` Python bootstrapping, `buildFilter.paths`, security headers, cache
  headers, and previous hashed-asset retention across deploys.

- **Zero-downtime preview before DNS cutover:** Validate the live `.onrender.com`
  preview end to end (videos, seeking, headers, deep links, Open Graph PNG) before
  updating Namecheap DNS.

- **Strict public-repository security boundary:** Keep zero credentials, Render API
  keys, service/workspace/blueprint IDs, deploy hooks, or live `.onrender.com` hostnames
  in Git, configure zero secrets on the Render static build (all build inputs come from
  the public repository and public `demos` GitHub release verified by SHA-256), and
  enforce secret/ID blocking automatically in `devtools/public_hygiene.py`.

## Non-Goals

- Adding AWS Route53, Cloudflare proxying, backend web services, databases, or email
  hosting. If `metabrowser.dev` later adds Google Workspace mail or multi-service
  subdomains, delegating Namecheap nameservers to Route53 or Cloudflare remains a clean
  future drop-in.
- Committing `.mp4` files to Git or changing how manuals are authored in `README.md` and
  `docs/`.

## Background

### Current DNS State

Live DNS inspection of `metabrowser.dev` shows Namecheap BasicDNS is already
authoritative and parked:

- `NS`: `dns1.registrar-servers.com.`, `dns2.registrar-servers.com.`
- `A @`: `192.64.119.241` (Namecheap parking page)
- `CNAME www`: `parkingpage.namecheap.com.`

### Comparison of Deployment Options

We compared three static-hosting topologies against `metabrowser.dev`’s requirements:

| Option | Stack | Strengths | Trade-Offs |
| --- | --- | --- | --- |
| **Option A (Recommended): GitHub + Render + Namecheap BasicDNS** | Render Static Site (`render.yaml`), GitHub `demos` release for MP4s, Namecheap BasicDNS | Zero AWS; free static tier on global CDN; full custom `Cache-Control` and security headers; same-origin `206` MP4 range seeking; PR previews; Namecheap supports apex `ALIAS` (only 2 DNS records) | Manual 2-record entry in Namecheap Advanced DNS once during cutover |
| **Option B: GitHub Pages + Namecheap BasicDNS** | GitHub Actions workflow + GitHub Pages | Zero Render account | Cannot set `Cache-Control: immutable` on `/assets/*`, `no-cache` on HTML, or security headers (`X-Content-Type-Options`, HSTS, `Referrer-Policy`); fixed 10-minute CDN TTL; no PR previews |
| **Option C: GitHub + Render + AWS Route53** | Same Render Blueprint as Option A, plus Route53 hosted zone | Scriptable DNS via `aws route53` CLI | Unnecessary AWS account, IAM profile, and hosted-zone complexity for a single static site with 2 DNS records |

**Recommendation:** Use **Option A (GitHub + Render + Namecheap BasicDNS)**. Route53 is
justified when a domain orchestrates many subdomains, auth CNAMEs, and mail records;
`metabrowser.dev` is a single static site and needs only two DNS records on Namecheap.

## Design

### 1. Root Render Blueprint (`render.yaml`)

Move `website/render.yaml` to repo-root [render.yaml](../../../../render.yaml) so Render
Blueprint auto-sync discovers it directly, and harden the static build:

- **Build environment (`uv` on Render static builds):**
  - Set `SKIP_INSTALL_DEPS: "true"` so Render skips auto-installing repo dependencies.
  - Set `UV_PYTHON_DOWNLOADS: "automatic"` because Render’s static build image disables
    uv managed Python downloads by default (`never`).
  - Run `unset UV_NO_MANAGED_PYTHON` inside `buildCommand` because Render exports
    `UV_NO_MANAGED_PYTHON`, which pins uv to system Python and conflicts with managed
    interpreters.
  - Bootstrap pinned `uv==0.13.10` with `python3 -m pip install uv==0.13.10` (no
    `--user`, because Render runs Python inside a virtualenv), then run
    `uv --config-file uv.toml sync --frozen --no-dev`.
- **Scoped rebuilds (`buildFilter.paths`):**
  - Rebuild only when website inputs change: `render.yaml`, `website/**`, `README.md`,
    `docs/**`, `images/metabrowser-icon.png`, `src/metabrowser/**`, `pyproject.toml`,
    `uv.lock`, and `uv.toml`.
  - Unrelated commits under `tests/**`, `apps/macos/**`, `devtools/**`, or
    `explorations/**` never trigger website deploys.
- **Custom domains and redirects:**
  - Declare `domains: [metabrowser.dev, www.metabrowser.dev]` (apex listed first as
    primary so Render automatically 301-redirects `www.metabrowser.dev` to
    `https://metabrowser.dev`).
- **Cache and security headers:**
  - `/assets/*`: `Cache-Control: public, max-age=31536000, immutable` (most-specific
    path overrides `/*`).
  - `/*`: `Cache-Control: no-cache` (immediate deploy visibility with ETag `304`
    revalidation on `/`, `/index.html`, `/docs/*`, and any future root files).
  - `/*` security headers: `X-Content-Type-Options: nosniff`,
    `Referrer-Policy: strict-origin-when-cross-origin`,
    `Strict-Transport-Security: max-age=31536000; includeSubDomains`,
    `X-Frame-Options: SAMEORIGIN`.
  - `/*.md`: `X-Robots-Tag: noindex` (keeps the raw Markdown twins emitted alongside
    `/docs/*.html` as agent and reader conveniences while HTML remains the sole search
    canonical).
- **PR previews:** Set `previews.generation: manual` (recommended because
  `buildFilter.paths` includes `src/metabrowser/**` and `docs/**`, so `automatic` would
  trigger redundant website preview builds on routine non-website PRs).

### 2. Verified Media Staging (`website/media-manifest.json` and `website/fetch_media.py`)

Keep `.mp4` binaries out of Git while guaranteeing deterministic, verified builds on
Render:

1. **Publish reviewed MP4s to the `demos` GitHub release:**
   - Upload the 8 reviewed MP4s (`overview`, `treemap`, `pulls`, `commits`, `documents`,
     `search`, `grouping`, `walkthrough`) with content-hashed filenames
     (`website-<key>-<sha12>.mp4`) to the existing `demos` GitHub release via a single
     helper script (for example `website/publish_media.py`), matching the
     immutable-asset pattern of `docs/demos/metabrowser-demo.json`.
   - Write `website/media-manifest.json` recording `release_tag`, `base_url`, and for
     each clip its `asset_name`, `size_bytes`, and `sha256`.
2. **Fetch and verify at Render build time (`website/fetch_media.py`):**
   - Download missing MP4s from `website/media-manifest.json` into a cache directory
     (`$XDG_CACHE_HOME/metabrowser-website-media`, persisted across Render builds) and
     copy/link matching posters from `website/posters/`.
   - Reject any file whose byte size or SHA-256 differs from the manifest before
     invoking `make website WEBSITE_MEDIA=...`.
   - Keep `make website` without `WEBSITE_MEDIA` working completely offline with stills
     so local checkouts and CI never require network downloads.

### 3. Hashed-Asset Retention Across Deploys (`website/render-asset-cache.sh`)

Persist previously published hashed assets through Render’s build cache to prevent 404s
for open tabs clicking a lazy-loaded feature clip or switching fonts across a live
deploy:

- Before building, restore previously published `assets/*` from
  `${XDG_CACHE_HOME:-$HOME/.cache}/metabrowser-website-assets` into
  `website/dist/assets`.
- Preserve retained prior hashed assets alongside the new build in `website/dist/assets`
  (or pass `--retain-previous` to `website/build.py`), save the union back to the Render
  build cache without preserving mtimes, and prune files unreferenced for more than 30
  days.

### 4. Modern Browser Favicon and Touch-Icon Set (`mb-l3ef`)

Adapt `images/metabrowser-icon.png` (and the app’s vector mark geometry in
`AppIconMarkGeometry.swift`) into a standard modern browser favicon bundle emitted by
`website/build.py` across `/` and `/docs/*`:

- Root `/favicon.ico` (multi-size `16x16` + `32x32` ICO for legacy browsers and
  crawlers) and `/apple-touch-icon.png` (`180x180` PNG).
- Modern `<link rel="icon">` entries (`favicon.svg` vector mark or crisp `32x32` PNG,
  plus `<link rel="apple-touch-icon" sizes="180x180">` and `/site.webmanifest` with
  `192x192` and `512x512` icons) without sending the unscaled 58 KB 512 px asset on
  every tab load.
- Verified by unit tests in `tests/test_website.py` (format magic, dimensions, `<link>`
  tags on `/` and `/docs/*`, and zero 404s on `/favicon.ico`).

### 5. Namecheap BasicDNS Cutover

Render Blueprint `domains` declare the association on Render; DNS records are entered
once in **Namecheap Dashboard -> Domain List -> `metabrowser.dev` -> Manage -> Advanced
DNS**:

1. **Before changing DNS:** Note any existing `TXT`, `MX`, or `CAA` records (preserve
   all mail or verification records; none are present today).
2. **Delete parking and IPv6 records:**
   - Remove the Namecheap parking `A` record (`192.64.119.241`) and parking `CNAME`
     (`www` -> `parkingpage.namecheap.com.`).
   - Remove any `AAAA` records for `@` or `www` (Render serves IPv4 only; stale `AAAA`
     records break TLS and routing).
3. **Add the two Render DNS records** (using the exact target shown in Render Dashboard
   -> Service -> Settings -> Custom Domains):

| Type | Host | Value | TTL |
| --- | --- | --- | --- |
| `ALIAS` (preferred) or `A` | `@` | `<service>.onrender.com` (for `ALIAS`) or Render-provided IP from Dashboard (for `A`, typically `216.24.57.1`) | `300` (5 min) during cutover, then `3600` |
| `CNAME` | `www` | `<service>.onrender.com` | `300` (5 min) during cutover, then `3600` |

4. **Verify and issue TLS in Render Dashboard:**
   - Click **Verify** for `metabrowser.dev` and `www.metabrowser.dev` in Render
     Dashboard -> Settings -> Custom Domains.
   - Render automatically provisions and renews TLS certificates via Let’s Encrypt /
     Google Trust Services and enables HTTP -> HTTPS and `www` -> apex 301 redirects.

### 6. Minimal Render Skills Strategy

The full official Render skills suite contains 10 skills (~536 KB total), most of which
cover stateful web services, Postgres, SSH, MCP, and runtime monitoring that a single
static site never uses.

To avoid bloating `metabrowser` while keeping ongoing static-site maintenance smooth,
vendor **only 3 lightweight Render skills (56 KB total)** plus **one thin repo-local
deployment skill (`mb-deploy-website`)** into `.agents/skills/`:

| Skill | Size | Maintenance Purpose |
| --- | --- | --- |
| `mb-deploy-website` | ~2 KB | Repo-local entry point (matching `mb-add-language` and `mb-add-plugin`) pointing to `website/README.md`, `render.yaml`, `website/media-manifest.json`, and the 3 Render skills below |
| `render-cli` | 20 KB | `render blueprints validate/create/plan/approve`, `render deploys`, `render logs`, `render login` (installed CLI is `render v2.46.1`) |
| `render-static-sites` | 24 KB | `runtime: static`, `staticPublishPath`, `Cache-Control` and security headers, PR previews |
| `render-domains` | 12 KB | Namecheap `ALIAS`/`CNAME`, TLS verification, `AAAA` removal |

Skip the remaining 7 Render skills (`render-web-services`, `render-mcp`,
`render-env-vars`, `render-monitor`, `render-debug`, `render-deploy`,
`render-blueprints`, saving ~480 KB). All 4 skills live in `.agents/skills/` so any
agent cloning `metabrowser` has focused website-deployment and Render static-site
guidance with minimal footprint.

### 7. Public-Repository Security Boundary

Because `jlevy/metabrowser` is a public open-source repository, the deployment setup
maintains a strict separation between shareable static-site workflow files and private
operational state:

- **Zero secrets on Render:** Both the repository and the `demos` GitHub release are
  public, and `website/fetch_media.py` verifies every downloaded MP4 against checked-in
  byte sizes and SHA-256 digests without any `GITHUB_TOKEN` or API key.
  The Render static site requires zero secret environment variables at build time or
  runtime.
- **Safe to commit (public workflow and build assets):** `website/build.py`,
  `website/fetch_media.py`, `website/media-manifest.json` (public GitHub release URLs
  and SHA-256 hashes), `website/render-asset-cache.sh`, declarative static-site
  `render.yaml` (no secrets, no service/workspace IDs, no deploy hooks), generic
  `website/README.md` runbook, `.agents/skills/mb-deploy-website/SKILL.md`, and the 3
  audited public Render skills (`render-cli`, `render-static-sites`, `render-domains`).
- **Never committed to Git (strictly local or dashboard-only):** `RENDER_API_KEY`,
  `~/.render/cli.yaml` OAuth tokens, Render service IDs (`srv-...`), team/owner IDs
  (`tea-...`, `usr-...`), blueprint/deploy IDs (`dep-...`, `sync-...`), Render deploy
  hook URLs, live `.onrender.com` service hostnames (use generic
  `<service>.onrender.com` placeholders in all docs and skills), registrar credentials,
  and account emails or billing details.
- **Disable default `.onrender.com` subdomain after cutover:** Once `metabrowser.dev`
  and `www.metabrowser.dev` verify and issue TLS certificates, disable the default
  `.onrender.com` subdomain in Render Dashboard -> Settings so requests to it return
  `404`.
- **Enforced by `make verify`:** Extend `devtools/public_hygiene.py` (with unit tests in
  `tests/test_public_hygiene.py`) to reject Render API keys (`rnd_...`), Render internal
  resource IDs (`srv-...`, `tea-...`, `dep-...`, `sync-...`), Render deploy hook URLs,
  and non-placeholder `*.onrender.com` hostnames across all tracked repository files.

### 8. Routine Release Process and Zero-Drift Version Maintenance (`mb-gzco`)

Keep `README.md`, `docs/guide-installation.md`, and `https://metabrowser.dev` always
pointing at the latest published releases without repetitive manual version edits:

- **Zero hardcoded versions in `README.md`:** CLI commands always use
  `uv tool install metabrowser@latest` and `uvx metabrowser@latest serve .`, and the
  macOS app install step links to [metabrowser.dev](https://metabrowser.dev) and
  [GitHub Releases](https://github.com/jlevy/metabrowser/releases) (`macOS App v*`).
- **Single published-app pin (`apps/macos/PUBLISHED_VERSION`):** Distinct from
  `apps/macos/VERSION` (which advances in the app preparation PR *before* the signed,
  notarized DMG exists on GitHub Releases), `apps/macos/PUBLISHED_VERSION` holds only
  the latest published `macos-v*` semver.
  `website/manuals.py::quick_start()` reads it to build the homepage **Download for
  Mac** URL, `tests/test_macos_app_pins.py` enforces `PUBLISHED_VERSION <= VERSION` plus
  the presence of `apps/macos/release-notes/<PUBLISHED_VERSION>.md`, and `render.yaml`’s
  `buildFilter.paths` includes `apps/macos/PUBLISHED_VERSION` so bumping that single
  line automatically redeploys `metabrowser.dev` with zero 404 window and zero secrets.
- **Minimal version surface in `docs/guide-installation.md`:** Only the single
  `test_user_guide_values.py`-enforced minimum CLI requirement
  (`the app needs metab X.Y.Z or later`) names a release number; all other links point
  to `metabrowser.dev` or GitHub Releases, and checksum verification uses a
  `version=<VERSION>` template.
- **Exact release cadence:**
  1. **CLI-only (`vX.Y.Z`):** Edit `CHANGELOG.md`, rehearse, tag `vX.Y.Z`, publish to
     PyPI + GitHub Release.
     **Zero README or website edits.**
  2. **macOS app-only (`macos-vA.B.C`):** Edit `apps/macos/VERSION`, release notes (and
     `minimumRelease`/`Info.plist`/`docs/guide-installation.md` only if the required CLI
     changed), rehearse, tag, verify on a physical Mac, publish
     `--draft=false --latest=false`, then bump `apps/macos/PUBLISHED_VERSION` to `A.B.C`
     so Render auto-updates `metabrowser.dev`.
  3. **Paired CLI + macOS app (most common):** Run step 1 first (`vX.Y.Z` live on PyPI),
     then step 2 qualified against published `metabrowser==X.Y.Z`
     (`minimumRelease = [X, Y, Z]`, `isReleased = true`), ending with the 1-line
     `apps/macos/PUBLISHED_VERSION` promotion.

## Implementation Plan

### Sequenced Runbook (Human vs. Agent Ownership)

Only **two brief human checkpoints** require your credentials or browser sessions; the
agent executes every other step end to end.

1. **[Agent] Install minimal Render skills and local `mb-deploy-website` skill:** Add
   `mb-deploy-website`, `render-cli`, `render-static-sites`, and `render-domains` into
   `.agents/skills/` and expand `website/README.md` into the permanent deploy runbook.
2. **[Agent] Review and land existing website stack:** Run independent code reviews on
   PRs `#1365`, `#1386`, and `#1387`, address any findings, verify CI green on each
   layer, and merge bottom-up to `main`.
3. **[Agent] Publish reviewed MP4 clips and commit media manifest (`mb-33bi`):**
   - Upload the 8 reviewed MP4s (`website/media/*.mp4`) as content-hashed assets
     (`website-<key>-<sha12>.mp4`) to the existing GitHub `demos` release.
   - Commit `website/media-manifest.json` (release tag, URLs, byte sizes, SHA-256
     digests), `website/fetch_media.py`, `website/render-asset-cache.sh`, and unit tests
     in `tests/test_website.py`.
4. **[Agent] Promote and harden `render.yaml` (`mb-33bi`):**
   - Move `website/render.yaml` to repo-root `render.yaml` with `UV_PYTHON_DOWNLOADS`,
     `unset UV_NO_MANAGED_PYTHON`, pinned `uv==0.13.10`, `buildFilter.paths`, `domains`,
     security headers, and `/*` `no-cache` + `/assets/*` `immutable` rules.
   - Validate offline with `render blueprints validate render.yaml` and `make verify`,
     open the deployment PR, watch CI green, and merge to `main`.
5. **[Human, Checkpoint 1] Authenticate Render CLI:**
   - Run `render login` once in a terminal (completes OAuth in your browser and selects
     the Render workspace; replaces the expired token currently on this machine).
   - If Render has not yet been granted access to the `jlevy/metabrowser` GitHub repo,
     approve the GitHub repository connection when prompted by Render.
6. **[Agent] Provision Render Static Site and verify `.onrender.com` preview
   (`mb-33bi`):**
   - Run `render blueprints create` / `render blueprints approve` (using installed
     `render v2.46.1`) and watch the initial build and deploy via `render deploys` and
     `render logs`.
   - Run automated HTTP checks against `https://<service>.onrender.com`: `200` on `/`
     and `/docs/*`, `Cache-Control: no-cache` on HTML, `immutable` on `/assets/*`,
     `206 Partial Content` range response on MP4 clips, security headers, and
     `og-image-*.png`.
   - Verify live video playback, Settings menu, light/dark themes, and Sans/Serif docs
     toggling in Chrome against the preview URL, then print the exact 2 DNS records
     using the live `<service>.onrender.com` target from Render.
7. **[Human, Checkpoint 2] Update 2 DNS records in Namecheap (`mb-j5id`):**
   - In **Namecheap -> Domain List -> `metabrowser.dev` -> Manage -> Advanced DNS**:
     delete parking `A @` (`192.64.119.241`), parking `CNAME www`
     (`parkingpage.namecheap.com.`), and any `AAAA` records; add `ALIAS @` ->
     `<service>.onrender.com` (or Render-provided `A` IP) and `CNAME www` ->
     `<service>.onrender.com` at TTL `300`.
   - Click **Verify** in Render Dashboard -> Settings -> Custom Domains if needed to
     trigger immediate TLS issuance, then disable the default `.onrender.com` subdomain
     in Render Settings once custom-domain HTTPS is live.
8. **[Agent] Post-cutover verification, README link, and bead closeout (`mb-j5id`):**
   - Poll `dig` until `metabrowser.dev` and `www.metabrowser.dev` resolve to Render.
   - Verify HTTPS/TLS on both hosts, `301` redirect from `www.metabrowser.dev` to
     `https://metabrowser.dev/`, cache/security headers, `206` MP4 seeking, `/docs/*`
     deep links, and Open Graph `og-image-*.png`.
   - Open a small follow-up PR linking `https://metabrowser.dev` from `README.md`, close
     beads `mb-33bi`, `mb-j5id`, and epic `mb-nh92`, and run `tbd sync`.
   - Remind you to raise Namecheap TTL from `300` to `3600` once satisfied.

## Testing Strategy

- **Unit tests (`tests/test_website.py` and `tests/test_public_hygiene.py`):** Verify
  `website/fetch_media.py` enforces manifest schema, byte size, and SHA-256 integrity,
  reuses cached files without re-downloading, and never leaves partial files on failure;
  verify `render.yaml` declares `staticPublishPath`, `Cache-Control` rules, security
  headers, and `domains` without secrets or internal IDs; verify
  `devtools/public_hygiene.py` rejects Render API keys, resource IDs, deploy hooks, and
  hardcoded `.onrender.com` hostnames.
- **Live Render preview and post-cutover verification:**
  - `curl -sI https://<host>/` returns `200`, `Cache-Control: no-cache`, HSTS,
    `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `X-Frame-Options`.
  - `curl -sI https://<host>/assets/site-*.css` returns
    `Cache-Control: public, max-age=31536000, immutable`.
  - `curl -sI -H 'Range: bytes=0-1023' https://<host>/assets/overview-*.mp4` returns
    `206 Partial Content` with `Content-Range` and `immutable` caching.
  - `curl -sI https://www.metabrowser.dev/` returns `301` -> `https://metabrowser.dev/`.
  - `curl -sI https://<host>/docs/installation.html` and `/docs/cli.html` return `200`.
  - `curl -sI https://<host>/assets/og-image-*.png` returns `200`, `image/png`.
  - Verify live playback, Settings menu, light/dark themes, and Sans/Serif docs toggle
    in a real browser against `https://metabrowser.dev`.

## Rollout Plan

1. Verify everything on the live `.onrender.com` URL before touching Namecheap DNS.
2. Perform the 2-record Namecheap update with `TTL = 300`, verify HTTPS and redirects,
   then raise TTL to `3600`.
3. **Rollback:** Render supports one-click instant rollback to any prior deploy in the
   Dashboard; reverting `main` also triggers an atomic redeploy.
   Retained hashed assets prevent 404s across rollbacks.

## Confirmed Decisions

1. **Deployment stack:** Option A (GitHub `demos` release + Render Static Site +
   Namecheap BasicDNS, zero AWS).
2. **Minimal Render skills:** Vendor only the 3 focused skills (`render-cli`,
   `render-static-sites`, `render-domains`, 56 KB total) into `.agents/skills/`.
3. **Render PR previews:** Recommended `previews.generation: manual` (awaiting final
   confirmation; `main` auto-deploys on scoped commits either way).

## References

- [Website Design and Build Plan](plan-2026-12-30-metabrowser-website.md)
- [Root Render Blueprint](../../../../render.yaml)
- [Website README](../../../../website/README.md)
- Beads: `mb-nh92` (epic), `mb-l3ef` (modern favicon set), `mb-33bi` (media staging and
  Render preview), `mb-j5id` (DNS cutover and production verification)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
