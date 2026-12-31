# Metabrowser Website

Edit [index.md](index.md) for the homepage headline, example repositories, curated
feature tabs, feature cards, and manual highlights.
The first example (`This folder`) and first tab (`Overview`) are the defaults without
JavaScript. Each demo key names a WebP still and a matching MP4.

Update the [repository Quick Start](../README.md#quick-start) and
[installation guide](../docs/guide-installation.md) when publishing a release.
The homepage reads the disk image, release link, minimum macOS version, and `uvx`
browser command directly from Quick Start, and the build verifies agreement with the
installation guide.

## Architecture

The site uses Metabrowser’s own design system and KPress document engine:

- **Typography:** Self-hosted **Public** fontset (`Public Sans` + `Arimo` tabular
  numerals, `Gelasio`, and `Google Sans Code`) compiled via
  `metabrowser.fonts.compile_fontset_css("public", ...)` with `font_mode="host"`. The
  homepage sets headlines, controls, cards, and copy in Public Sans with subtle Gelasio
  italic highlights; `/docs/` renders manuals with a persisted **Sans / Serif**
  reading-font toggle and **System / Light / Dark** theme toggle.
- **Shared primitives:** Edit tokens, KPress accent/TOC bridges, controls, and reusable
  layout primitives (`.mb-command-bar`, `.mb-card-grid`, `.mb-doc-shell`,
  `.mb-doc-sidebar`) in [the app stylesheet](../src/metabrowser/static/styles.css)
  inside `standalone:start` / `standalone:controls` regions.
  Keep [site.css](site.css) strictly for site-specific placement and responsive layout.
- **Two-pane `/docs/` browser:** [manuals.py](manuals.py) maps `README.md` (Quick Start,
  What It’s Built For, Built-In Views, Scale), [docs/README.md](../docs/README.md), and
  every installed `metab docs` topic from
  [help_topics.py](../src/metabrowser/cli/help_topics.py) into `/docs/*.html` with a
  persistent left manual rail and KPress’s borderless blue docked TOC. Repository-only
  links resolve to GitHub.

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

Use [the Render Blueprint](render.yaml) with the repository root as build context.
Publish only `website/dist/`: HTML revalidates (`Cache-Control: no-cache`) and
content-hashed files under `/assets/*` carry long-lived `immutable` caching.
See the [site plan](../docs/project/specs/active/plan-2026-12-30-metabrowser-website.md)
for media staging and domain cutover checks.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
