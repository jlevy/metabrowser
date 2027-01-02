# Metabrowser Website

Edit [index.md](index.md) for the homepage headline, **Why a New Browser?**, curated
feature tabs, public repository examples, manual highlights, and colophon.
The first tab (`Overview`) is the default without JavaScript.
Each demo key names a WebP still and a matching MP4.

Shared product orientation and feature descriptions live in one place,
[README.md](../README.md), and are parsed into the homepage by [manuals.py](manuals.py)
so GitHub and `metabrowser.dev` never drift:

- The opening orientation paragraphs before `## Quick Start` render under **How Does It
  Work?** in the homepage overview flow (`readme_intro_html()`).
- The 6 bullets under `## What It’s Built For` render as the 2×3 homepage card grid
  (`readme_feature_cards()`, plus the optional single trailing note via
  `readme_built_for_note_html()`). Keep each bullet a single paragraph in
  `- **Title.** Body` format with no nested lists; relative `docs/*.md` links are
  rewritten automatically to `docs/*.html`.

[build.py](build.py) also applies a deterministic directional link arrow post-processor
(Lucide `arrow-right` for cross-page links, `arrow-down` for same-page jumps, and
`arrow-up-right` for external links off `metabrowser.dev`) while leaving chrome, tabs,
sidebars, and icon-led action buttons uncluttered.

The homepage and `releases.json` read the published macOS app release (`version` and
`minimum_cli`) from
[apps/macos/PUBLISHED_RELEASE.json](../apps/macos/PUBLISHED_RELEASE.json) (distinct from
`apps/macos/VERSION` and development `MetabRequirement.minimumRelease`, so an app
preparation PR never creates a broken download link or publishes an unreleased CLI floor
before the notarized disk image is published) and read the minimum macOS version and
`uvx` command from [Quick Start](../README.md#quick-start) (verified against the
[installation guide](../docs/guide-installation.md)). Updating
`apps/macos/PUBLISHED_RELEASE.json` on `main` after publishing a `macos-v*` release
automatically triggers a Render rebuild via `render.yaml`’s `buildFilter.paths`.

## Architecture

The site uses Metabrowser’s own design system and KPress document engine:

- **Typography:** Self-hosted **Public** fontset (`Public Sans` and `Arimo` tabular
  numerals, `Gelasio`, and `Google Sans Code`) compiled via
  `metabrowser.fonts.compile_fontset_css("public", ...)` with `mono_font="system"`. The
  homepage sets upright Gelasio display headings above Public Sans body copy, controls,
  and cards; `/docs/` renders manuals with Metabrowser’s Settings menu (**System / Light
  / Dark** theme and **Serif / Sans** reading font).
- **Shared primitives:** Edit tokens, KPress accent/TOC bridges, controls, and reusable
  layout primitives (`.mb-command-bar`, `.mb-card-grid`, `.mb-doc-shell`,
  `.mb-doc-sidebar`) in [the app stylesheet](../src/metabrowser/static/styles.css)
  inside `standalone:start` / `standalone:controls` regions.
  Keep [site.css](site.css) strictly for site-specific placement and responsive layout.
- **Two-pane `/docs/` browser and repository mirror:** [manuals.py](manuals.py) maps
  `README.md` (Quick Start, What It’s Built For, Built-In Views, Scale, Security),
  [docs/README.md](../docs/README.md),
  [skills/metabrowser/SKILL.md](../skills/metabrowser/SKILL.md), and every installed
  `metab docs` topic from [help_topics.py](../src/metabrowser/cli/help_topics.py) into
  `/docs/*.html` and `/docs/*.md` with a persistent left manual rail and KPress’s
  borderless blue docked TOC. Checked-in repository Markdown files, directories, and
  source/text files linked from the site are mirrored transitively under `/repo/` and
  `/raw/` so every repository link stays self-hosted on `metabrowser.dev`.

## Preview

From the repository root, run `make website` and open `website/dist/index.html` (or
serve `website/dist/` on loopback for clean `/docs/` links and HTTP byte ranges).
Set `WEBSITE_OUTPUT` to write to a different directory.

Run `node explorations/gui-demo/website/check.mjs http://127.0.0.1:PORT/` against a
loopback preview to verify Public Sans and Gelasio faces, light and dark themes, tab
parity against the live app stylesheet, two-pane sidebar navigation, Sans/Serif
toggling, and zero horizontal overflow on 375 px viewports.

The checkout includes [posters](posters/). Without `WEBSITE_MEDIA`, each showcase tab
shows its crisp WebP still and **Watch the demo** links to the
[README demo](../docs/demos/metabrowser-demo.json).
Pass `WEBSITE_MEDIA` (or place the reviewed movie set in git-ignored `website/media/`)
for muted inline looping clips and the full walkthrough modal.

## Feature Excerpts and Media

Keep full framed studio tours in
[explorations/gui-demo/scenarios/](../explorations/gui-demo/scenarios/) and unframed
`1600×1094` website feature excerpts in [film.py](film.py) and
[capture.mjs](../explorations/gui-demo/website/capture.mjs).
Run preflight checks before encoding and keep raw takes and MP4 sets outside Git:

```shell
uv run --frozen python website/film.py --check --masters "$TAKES" --captures "$CAPTURES"
uv run --frozen python website/film.py --masters "$TAKES" --captures "$CAPTURES" --output "$FILMS"
make website WEBSITE_MEDIA="$FILMS"
```

Pass `--posters-only` to refresh stills without encoding video, and copy reviewed WebP
files into `website/posters/`.

## Publish

Use the root [Render Blueprint](../render.yaml) with the repository root as build
context. It configures a static Render site with zero secrets, fetches the reviewed MP4
clips from [media-manifest.json](media-manifest.json) via
[fetch_media.py](fetch_media.py) (verifying byte sizes and SHA-256 digests against the
public `demos` GitHub release), and runs [render-asset-cache.sh](render-asset-cache.sh)
so previously published hashed assets stay live across deploys.

Publish only `website/dist/`: HTML revalidates (`Cache-Control: no-cache`) and
content-hashed files under `/assets/*` carry long-lived `immutable` caching.
Optional cookieless analytics are disabled by default (emitting zero third-party scripts
when unset) and can be enabled at build time via one Render environment variable:
`METABROWSER_CF_ANALYTICS_TOKEN` (Cloudflare Web Analytics),
`METABROWSER_UMAMI_WEBSITE_ID` (with optional `METABROWSER_UMAMI_SRC`), or
`METABROWSER_GOATCOUNTER_CODE` (GoatCounter).
Validate `render.yaml` offline with `render blueprints validate render.yaml`. Never
commit Render API keys, service/workspace IDs, deploy hooks, or live `.onrender.com`
hostnames to this public repository (`devtools/public_hygiene.py` rejects them in CI).

See the
[Render deployment plan](../docs/project/specs/active/plan-2026-12-31-metabrowser-website-render-deploy.md)
and [site plan](../docs/project/specs/active/plan-2026-12-30-metabrowser-website.md) for
media publication, Render Blueprint provisioning, and DNS cutover checks.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
