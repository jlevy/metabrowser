# Feature: Badge, Chip, and Icon System Rigor

**Date:** 2026-12-24 (last updated 2026-12-27)

**Author:** Joshua Levy, with Antigravity

**Status:** Done (2026-12-25) — Implemented across formal PR stack `#1197` (Layers 1–10)
under `mb-sxf3`. Follow-on design-system consistency passes landed on `main` in #1260
(`7013e163e`, `mb-uhj1`: nav header control reorder and unified frameless chrome
hover-border contract), #1262 (`215d2631d`, `mb-8ywo` and `mb-4w48`: square static
status displays and multi-part row-button exclusion from clickable-chip pill rules), and
#1263 (`338ed1855`, `mb-mp9s`: square chart and legend color swatches via
`--swatch-size` and `--swatch-radius`).

## Overview

A systematic survey across core (`static/`), the `github` plugin, and all 17 other
built-in plugins found three colliding vertical-alignment models for badges and chips,
inconsistent padding and box heights across sibling controls, mixed square and rounded
corners that do not match clickability, and an icon catalog that tracks inventory parity
without enforcing a SoftSchema contract or visual weight.

This plan stabilizes the worst visual defects first, establishes explicit **compact**
(`16px`) and **standard** (`18px` branch/tag, `20px` status/PR badge, `24px` filter
pill) size tiers with shared primitives, aligns corner radius strictly with
interactivity (square for static/structural, rounded for clickable), and upgrades the
icon catalog to a SoftSchema-validated definition covering semantics, usages, loading
tiers, stroke weights, and optical bounds.

## Goals

- Center badge and chip text cleanly in both themes and font sets (`Clean` Source Sans 3
  and `System` SF Pro), verified by rendered pixel bounds in Chrome and WebKit rather
  than untrimmed line-box approximations.
- Align inline icons inside badges, chips, and text-adjacent rows optically to the
  visual center weight of lowercase text (the crossbar of lowercase `e`, extending
  slightly below the baseline), removing every double-offset rule.
- Standardize two explicit density tiers across badges and branch chips:
  - **Compact (`16px`):** branch chips in space-tight contexts (Git commit history
    lines, dense tables) and compact badges/tags where row height is constrained.
  - **Standard:** branch chips and tags at **`18px`** (never `20px`, since branch names
    tend to be long), status and PR badges at **`20px`** everywhere (unifying
    `.file-header-badge` `22px` and `.github-pull-badge` `20px`), and filter/action
    pills at **`24px`** (`--chip-height`).
- Right-size the PR stack trigger chip (`[Layers] 12/12`, `.github-pull-stack-trigger`)
  from `26px` to **`20px`** with a **`12px`** (`--toggle-chevron-size`) `layers` icon so
  it sits level with `Open` and `Checks failing` on the same row.
- Enforce semantic corner radius by construction:
  - **Square corners (`--radius-chrome: 0`)** for static highlighting and structural
    chrome (non-clickable status badges, static PR labels and tags, borders, boxes, menu
    borders).
  - **Rounded corners (`--radius-tag: 3px` for clickable internal badges, tags, and
    buttons; `--radius-pill: 999px` for filter pills)** for **internal in-app actions
    and navigation** (such as PR header Readiness links to the Checks tab and the PR
    stack trigger). External destinations (such as Checks tab `item.action` links to
    GitHub Actions or third-party CI) stay on dedicated external links/buttons with a
    GitHub icon or external indicator, while their status badge remains static and
    square.
  - **Explicit exception — branch/ref chips (`.git-ref`):** branch chips keep their
    distinct visual identity (`--radius-tag: 3px`, tinted ground, bold) everywhere
    because they are normally clickable and recognized as refs.
- Replace regex-parsed Markdown-only icon tracking with a SoftSchema contract and
  structured catalog (`icon-catalog-v1.schema.yaml` and `icon-catalog.yaml`) defining
  each icon’s semantics, meaning, source, loading tier, viewBox, render mode, stroke
  width, ink bounds, and usages, and normalize visual weight and sizing tokens across
  all icons.

## Non-Goals

- Redesigning semantic color hues or status palettes (Primer tones, file-family OKLCH
  hues), except fixing `.badge-live` contrast (`2.64:1` → ≥`4.5:1`) and invisible
  `--viz-surface`-on-`--bg` badge backgrounds.
- Changing ordinary text buttons (`.btn`) outside `.github-pull-stack-trigger` and
  `.table-live-pill`.
- Introducing arbitrary per-plugin badge heights or one-off SVG sizing literals.
- Changing server API routes or persisted cache schemas.

## Background

### Three Colliding Vertical-Alignment Models

Measured against `12px` Source Sans 3 (`1cap ≈ 7.92px`, `1ex ≈ 5.83px`, lowercase
`e`-crossbar `≈ 2.9–3.2px` above baseline):

1. **Untrimmed `line-height` centering (`~0.93px` too high).** Used by `.git-ref`,
   `.chip`, `.counterpart`, `.github-pull-stack-trigger`, `.source-ref-selector-badge`,
   `.table-ref`, `.table-chip`, `.kbd`, and `.chip-badge`. As documented in
   `src/metabrowser/static/styles.css`, an untrimmed `12px` Source Sans 3 line box
   leaves `3.14px` above capitals and `5px` below the baseline, lifting text `~0.93px`
   high.
2. **`text-box: trim-both cap alphabetic` (`~1.05px` low on lowercase text).** Used only
   by `.file-header-badge`, `.github-pull-badge`, and `.github-pull-label`. Title Case
   labels (`Open`, `Success`) center their capitals, but all-lowercase labels (`bug`,
   `chore`, `running`, `thinking`, `request`) leave `~5.1px` empty above x-height vs
   `~3.0px` below baseline—pushing descenders (`g`, `p`, `q`, `y`) within `~0.24px` of
   the bottom border in `16px` labels.
3. **Double-shifted icons (`~2.04px` above lowercase `e`-crossbar).** Inside
   `[ Checks failing ]`, `[ Success ]`, and `[ Met ]`,
   `src/metabrowser/builtin_plugins/github/styles.css` centers the `14px` SVG on `1cap`
   via `vertical-align: calc((1cap - 14px) / 2)` and then also applies
   `translate: 0 -1px` (`--text-icon-offset-y`) on `.github-pull-badge-glyph > svg`,
   leaving `~1.6px` top clearance vs `~3.6px` bottom clearance for circular glyphs.
   Similarly, `svg.category-icon` receives both `vertical-align: -2px` and
   `translate: 0 -1px`.

### Icon Catalog State

`docs/design-system-icons.md` and `tests/test_icon_catalog.py` already provide strong
bidirectional inventory parity across ten icon sources (`Registry`, `Shell`, `Plugin`,
`View bundle`, `CSS mask`, `Text`, `Letter`, `SF Symbol`, `App glyph`, `App mark`).
However, the catalog lives solely as hand-edited Markdown tables parsed by regexes with
no SoftSchema contract, and no check guards:

- Visual weight and stroke-width consistency (`stroke-width: 2.5` on `.toggle-chevron`
  and `.fold-expander::before` vs `stroke-width: 2` on
  `.section-disclosure-trigger::after`; solid edge-to-edge `16×16` Octicon `github` mark
  vs padded `24×24` Lucide strokes; `checkCheck` ink height `11.5/24` vs `20/24` circle
  glyphs).
- Ad-hoc Unicode UI controls (`▾`, `×`, `→`/`←`, `↑`/`↓`) and platform-dependent
  `<text>` SVGs (`ICONS.serif`, `ICONS.sans`).
- Missing `stroke-linecap`/`stroke-linejoin` (`destinationGlyphs.issue`), hardcoded
  literal `px` SVG dimensions (`12px` on `.git-ref-menu-caret > svg`, `16px` on
  `.menu-seg svg`), and startup-registry loading-tier departures.

## Design

### Optical Alignment Model

- Every badge, tag, branch chip, and filter pill uses
  `display: inline-flex; align-items: center; justify-content: center;` with explicit
  `font-family: var(--font-sans)` (unless explicitly opting into mono), explicit
  `font-size`, explicit `line-height`, and `white-space: nowrap`.
- **Single optical icon offset:** remove all double offsets
  (`.github-pull-badge-glyph > svg`, `svg.category-icon`) and blanket `-1px` translates
  on standalone icons (`.github-pull-wide-state`, `.github-pull-wide-readiness`, `24px`
  title icons).
- **Lowercase `e`-crossbar target:** derive one font-metric token (targeting the visual
  center of lowercase x-height, extending slightly below baseline rather than above cap
  center) and verify in real Chrome and WebKit across `Clean` (Source Sans 3) and
  `System` (SF Pro) in both themes, using circular (`circle-x`, `circle-check`,
  `clock`), stroked (`check-check`, `file-diff`), and filled (`github`) icons.

### Two-Density, Three-Role Geometry Matrix

| Role | Compact (`16px`) | Standard | Padding | Gap | Font / Weight | Icon | Primary Consumers |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Branch chip / Tag** (`.git-ref`, `.mb-tag`) | `16px` (`--compact-chip-height`) | **`20px`** (`--badge-height`, `.git-ref-standard`) | `0 4px` compact / `0 6px` standard | `4px` | `11.05px` compact ref / `13px` standard ref (`--nav-font-size`), `700` refs, `500`–`400` tags | `12px` | `.git-ref` (compact in Files-tab chooser trigger, commit history, ref-chooser menus, & dense tables; `20px` in PR/Stack/`/pulls`/commit headers), `.github-pull-label`, `.github-pull-required`, `.repo-pulse-topic`, `.source-ref-selector-badge`, `.table-ref`, `.table-stored-mark` |
| **Status / PR badge** (`.file-header-badge`, `.github-pull-badge`) | `16px` (optional compact modifier) | **`20px`** (`--badge-height`) | `0 5px` compact / `0 8px` standard | `4px` | `12px` / `700` sans | `12px` compact / `13px`–`14px` standard | PR state, stack tally, readiness, CI checks, requirements, review state, `Guided Review`, PR stack trigger (`20px`), run/session status, event kinds, `Bot`/`Unlinked`, `Shallow` |
| **Filter / Action pill** (`.chip`, `.chip-group`) | — | **`24px`** (`--chip-height`) | `0 10px` | `5px` | `12px` / `400` (`500` active) | `14px` | `.chip`, `.chip-group`, `.counterpart-group`, `.table-chip`, `.table-live-pill`, `.repo-pulse-count-chip` |

### Corner-Radius Semantics

| Element Kind | Radius Token | Rationale |
| --- | --- | --- |
| Static status badges, non-clickable PR labels/tags, borders, boxes, menu borders | `--radius-chrome` (`0`) | Highlights and structure; signals non-interactive state |
| Clickable internal badges, tags, and PR stack trigger (in-app actions/navigation) | `--radius-tag` (`3px`) | Signals clickability for internal actions consistently; external links use a dedicated link/button with a GitHub or external indicator |
| Branch/ref chips (`.git-ref`, explicit exception) | `--radius-tag` (`3px`) | Distinct ref identity; normally clickable everywhere |
| Filter pills and pill action groups | `--radius-pill` (`999px`) | Existing filter-control convention |

Core’s clickable-chip rules (`static/styles.css:9350-9417`) become the single owner of
interactive radius, hover overlay (`--chip-hover-overlay`), cursor, underline
suppression, and inset focus ring, so an interactive badge cannot accidentally render
square or a static badge rounded.

### SoftSchema Icon Catalog Architecture

Follow the repository’s existing SoftSchema convention
(`src/metabrowser/data/cache-format/schemas/*.schema.yaml`):

- Add `src/metabrowser/data/icons/icon-catalog-v1.schema.yaml` defining each icon
  record: `id`, `upstream` (`lucide` id, `octicon`, `kpress`, `sf-symbol`, or `custom`),
  `source` (`Registry`, `Shell`, `Plugin`, `View bundle`, `CSS mask`, `Text`, `Letter`,
  `SF Symbol`, `App glyph`, `App mark`), `loading_tier` (`eager`, `prefetched`,
  `on-demand`, `native`), `meaning`, `usages` (semantic roles and rules), `defined_in`,
  `view_box`, `render_mode` (`stroke` or `fill`), `stroke_width`, `ink_bounds`
  (normalized vertical/horizontal coverage in viewBox units), `ink_token`, `size_token`,
  and optional `optical_notes`.
- Add `src/metabrowser/data/icons/icon-catalog.yaml` as the single structured inventory
  validated by `softschema` and checked bidirectionally by `tests/test_icon_catalog.py`
  against code and `docs/design-system-icons.md`.
- Measure ink coverage and effective stroke weight per glyph so thin outliers
  (`checkCheck` `11.5/24` vs `20/24` circles, `stroke-width: 2` vs `2.5` chevrons) and
  heavy outliers (`16×16` solid Octicon) are explicitly normalized or compensated.

### Shortcomings Catalog

| ID | Area | Shortcoming | Phase | Bead |
| --- | --- | --- | --- | --- |
| B1 | GitHub / Core icons | Double-shifted icons on `.github-pull-badge-glyph > svg` (`vertical-align` + `-1px`) and `svg.category-icon` (`-2px` + `-1px`); narrow `<37.05em` textless readiness icon baseline bug; blanket `-1px` on standalone `20×20` and `24px` icons | 1 | `mb-n4hn` |
| B2 | Immediate bugs | `.github-pull-required` `14px`-in-`16px` overflow; `.repo-pulse-topic` oversized `25px`; `overflow: hidden` baseline shifts on `.github-pull-stack-tally` and `.github-pull-wide-labels`; `.file-header-badge` inheriting mono in `agents`; `.event-log-kind` stretching to `88px` above `560px`; `Bot` badge `0px` gap in `contributors`; 5 invisible `--viz-surface` badge backgrounds; `.badge-live` `2.64:1` contrast & missing reduced-motion; `.compression-badge` `7px`/`9px` overflow; `.table-stored-mark` raw `display: inline`; `.table-chip-remove` centering; `/pulls` branch chips missing `{ kind: "remote" }`; `sqlite` `"VT"` overflow in `14px` `.tree-container-badge` | 1 | `mb-c1nj` |
| B3 | Missing gates | No Chrome pixel ink-centering test for badges/chips/icons; no CSS gate preventing double offsets, untrimmed line-box drift, invisible badge fills, reduced-motion gaps, or literal `px` icon sizes | 1 | `mb-06g7` |
| B4 | Size tiers & primitives | No compact (`16px`) vs standard (`18px` ref/tag, `20px` badge, `24px` pill) tokens; `.counterpart-group` `22px` vs `24px`; `.table-live-pill` `26px` square `.btn` next to `24px` `.table-chip`; `.file-header-badge` `22px` vs `.github-pull-badge` `20px`; no shared JS badge/tag builder (6+ hand-built sites) | 2 | `mb-4j6k` |
| B5 | GitHub / Diff rows | PR stack trigger (`[Layers] 12/12`) `26px` tall with oversized icon next to `20px` badges; fixed sizer slots give `"Open"`/`"Blocked"` wide empty padding; variable-width Checks tab badges stagger check names; Review card head uses single ASCII space; Guided Review PR rows top-align vs centered commits; `.diff-file-kind` `14px` unfixed width vs `12px`/`14px` tree badge; `.github-pull-stack-other` cramped `1px` margin | 2 | `mb-8p74` |
| B6 | Corner semantics | Square vs rounded corners do not consistently match static vs clickable affordance across status badges, CI check badges, readiness links, labels, refs, and stack trigger | 3 | `mb-0rkx` |
| B7 | Badge/Chip docs | `docs/design-system.md`, `docs/project/architecture/arch-interface-git-history.md`, and plugin docs describe old single-size branch chips and mixed radii | 3 | `mb-y6tt` |
| B8 | Icon SoftSchema | `docs/design-system-icons.md` tables have no SoftSchema contract or structured YAML catalog | 4 | `mb-sfyk` |
| B9 | Icon semantics & Unicode | Ad-hoc Unicode controls (`▾`, `×`, `→`/`←`, `↑`/`↓`), `<text>` `serif`/`sans` SVGs, `destinationGlyphs.issue` missing linecaps, startup-registry departures | 4 | `mb-i490` |
| B10 | Icon weight & size | Mixed chevron stroke weights (`2` vs `2.5`), `16×16` solid Octicon vs `24×24` stroked Lucide, `checkCheck` (`11.5/24`) vs circles (`20/24`), literal `12px`/`16px` SVG rules, uncompensated optical bounds | 4 | `mb-zueb` |

### Existing Tests & Docs to Update in Lockstep

- `tests/test_design_vocabulary.py`: `test_branch_chips_are_one_size_everywhere`,
  `test_badges_center_their_capitals_in_the_box_they_had`,
  `test_the_clickable_chip_rules_name_one_list_of_atoms`,
  `test_branch_chips_are_bold_and_square`,
  `test_status_and_badge_inks_read_in_both_themes`.
- `tests/test_chip_affordance_chrome.py` and `tests/test_text_icons_chrome.py`.
- `tests/test_icon_catalog.py`.
- `docs/project/architecture/arch-interface-git-history.md` (`#### One Size` section).

## Implementation Plan

### Phase 1: Immediate Stabilization, Optical Alignment Fixes, and Measurement Gates

- [x] (`mb-n4hn`) Remove double offsets on `.github-pull-badge-glyph > svg` and
  `svg.category-icon`, fix the narrow `<37.05em` readiness-icon baseline bug, remove
  blanket `-1px` translates on standalone `20×20` and `24px` icons, add missing optical
  alignment on `.repo-pulse-inline-icon`, `.view-header-standing-icon`, and
  `.link-card-mark`, and align badge icons optically to the lowercase `e`-crossbar.
- [x] (`mb-c1nj`) Fix immediate badge/chip defects: `.github-pull-required` (`12px`,
  `white-space: nowrap`), `.repo-pulse-topic` (`12px`, compact height),
  `overflow: hidden` baseline bugs on `.github-pull-stack-tally` and
  `.github-pull-wide-labels`, `.file-header-badge` explicit `--font-sans` and
  `line-height`, `.event-log-kind` `justify-self: start` at all widths, `Bot` badge gap
  and alignment in `contributors`, visible fills on the 5 `--viz-surface` badge
  variants, `.badge-live` AA contrast and `prefers-reduced-motion`, `.compression-badge`
  box-sizing overflow, `.table-stored-mark` `display: inline-flex`, `.table-chip-remove`
  centering, `/pulls` branch chips `{ kind: "remote" }`, `sqlite` `"VT"` width in
  `.tree-container-badge`, and bordered card/bar header optical text centering
  (`.github-pull-card-head`, `.github-pull-guide-card-head`, `.diff-file-bar`).
- [x] (`mb-06g7`) Add a Chrome pixel optical-alignment test
  (`tests/test_badge_alignment_chrome.py`) checking text and icon vertical centers
  across Title Case, ALL CAPS, and all-lowercase labels on both `Clean` and `System`
  fonts in light and dark themes, plus CSS structural gates banning double offsets,
  invisible badge fills, missing reduced-motion stops, and literal `px` icon sizes.

### Phase 2: Compact & Standard Size System, Stack Chip Fix, and Shared Primitives

- [x] (`mb-4j6k`) Add compact (`16px`) and standard (`18px` branch/tag, `20px` status/PR
  badge, `24px` filter pill) CSS tokens and shared JS badge/tag helpers, unifying
  `.file-header-badge` (`22px` → `20px`), `.github-pull-badge` (`20px`),
  `.counterpart-group` (`22px` → `24px`), `.table-live-pill` (`26px` → `24px` pill), and
  giving `.git-ref` compact (`16px`) for commit histories/dense tables and standard
  (`18px`) for headers.
- [x] (`mb-8p74`) Right-size `.github-pull-stack-trigger` (`[Layers] 12/12`) from `26px`
  to `20px` with a `12px` (`--toggle-chevron-size`) `layers` icon; harmonize PR header
  row, Checks tab column alignment, Review card head spacing, Guided Review PR row
  centering, `.github-pull-stack-other` spacing, and `.diff-file-kind` width.

### Phase 3: Clickable-Rounded vs Static-Square Corner Semantics and Badge Docs

- [x] (`mb-0rkx`) Enforce semantic corner radius in core clickable-chip rules: square
  (`--radius-chrome: 0`) for static status/structural badges, non-clickable PR labels
  and tags, and Checks tab status badges paired with external links; rounded
  (`--radius-tag: 3px`) for clickable internal badges/tags and the PR stack trigger;
  `.git-ref` branch chips keeping `--radius-tag: 3px` as the explicit ref exception; and
  `--radius-pill: 999px` for filter pills.
- [x] (`mb-y6tt`) Reconcile `docs/design-system.md`,
  `docs/project/architecture/arch-interface-git-history.md`, and plugin badge/chip
  documentation with the new tiers, optical alignment rule, and corner semantics.

### Phase 4: Systematic Icon Catalog (SoftSchema), Semantic Audit, and Visual Weight

- [x] (`mb-sfyk`) Define `src/metabrowser/data/icons/icon-catalog-v1.schema.yaml` and
  `src/metabrowser/data/icons/icon-catalog.yaml` with `softschema`, deterministically
  generating the inventory tables in `docs/design-system-icons.md` between
  `<!-- BEGIN/END GENERATED ICON TABLES -->` markers (prose stays hand-authored) and
  wiring `tests/test_icon_catalog.py` plus `make lint-check` to validate in both
  directions.
- [x] (`mb-i490`) Audit every icon’s meaning, semantics, and loading tier; replace
  ad-hoc Unicode UI controls (`▾`, `×`, `→`/`←`, `↑`/`↓`) and `<text>` SVGs where
  appropriate; add missing `stroke-linecap`/`stroke-linejoin` on
  `destinationGlyphs.issue`; and resolve startup-registry departures noted in
  `docs/design-system-icons.md`.
- [x] (`mb-4wzw`) Replace the page-shaped `fileQuestionMark` (Lucide
  `file-question-mark`) icon on the PR “Status unavailable” badge with a status
  question-mark glyph (Lucide `circle-question-mark` / `circle-help`), updating the
  catalog, docs, and any referencing tests.
- [x] (`mb-zueb`) Normalize visual weight, stroke width (`2` vs `2.5` chevrons), ink
  bounds (`checkCheck` vs circular glyphs, solid `16×16` Octicon vs stroked `24×24`
  Lucide), and literal `px` icon sizes, adding automated ink-bounds and stroke-weight
  checks to `tests/test_icon_catalog.py` and Chrome measurements.

## PR and Stack Boundaries

Implementation beads are finer than review units.
Intended formal GitHub PR stacks:

- **Stack 1 (Phase 1 — Stabilization & Gates):** Layer 1 (`mb-n4hn`, `mb-c1nj` optical
  and immediate bug fixes), Layer 2 (`mb-06g7` Chrome alignment and CSS structural
  gates).
- **Formal Stack `#1197` (consolidated continuation):**
  - Layer 1 (`mb-4j6k` tokens, shared primitives, compact/standard tiers)
  - Layer 2 (`mb-8p74` pull-request stack trigger sizing and GitHub/Diff row
    harmonization)
  - Layer 3 (`mb-0rkx` square-static vs rounded-clickable internal badge rules and
    `.git-ref` exception, `mb-ryee` solid-inverse branch chips everywhere with additive
    `HEAD` ring, `mb-8us2` two-line branch action menu header, `mb-r0vi` natural-width
    PR state and readiness badges)
  - Layer 4 (`mb-y6tt` docs reconciliation)
  - Layers 5–7 (`mb-sfyk` SoftSchema contract and catalog, `mb-i490`
    semantic/Unicode/registry cleanup, `mb-4wzw` PR “Status unavailable” status
    question-mark icon, `mb-zueb` visual-weight, stroke-width, and ink-bounds
    normalization + gate)

## Testing Strategy

- **Pixel optical alignment:** `tests/test_badge_alignment_chrome.py` measuring ink
  top/bottom clearance and icon-to-`e`-crossbar offset across `Clean` and `System`
  fonts, light and dark themes, and Title Case / ALL CAPS / all-lowercase labels.
- **Interactive affordance & contrast:** `tests/test_chip_affordance_chrome.py` and
  `tests/test_design_vocabulary.py` (evolving
  `test_branch_chips_are_one_size_everywhere` to validate the two explicit
  compact/standard tokens, and extending
  `test_the_clickable_chip_rules_name_one_list_of_atoms` to assert rounded-clickable vs
  square-static radius).
- **Icon catalog & weight:** `tests/test_icon_catalog.py` validating `icon-catalog.yaml`
  against `icon-catalog-v1.schema.yaml`, code usages, stroke-width consistency, and
  ink-bounds ratios; `tests/test_text_icons_chrome.py`.
- **Handoff gate:** `make verify` for each PR boundary.

## Rollout Plan

Ship Phase 1 first to fix the most visible vertical misalignments and lock in Chrome
pixel measurements. Ship subsequent layers on formal Stack `#1197` so each visual, docs,
and schema change is straightforward to review cleanly in order.

## Settled Decisions

- **D1 — Internal vs external action affordance:** Rounded interactive badges
  (`--radius-tag`) are the default policy for internal in-app actions and navigation
  (such as the PR header Readiness link jumping to the Checks tab and the PR stack
  trigger opening the stack menu).
  External destinations (such as Checks tab `item.action` links to GitHub Actions or
  third-party CI) stay on dedicated external links/buttons carrying a GitHub icon or
  external indicator (`checkLink`), while the Checks tab status badge stays static and
  square (`--radius-chrome`).
- **D2 — PR stack trigger icon size:** Inside the `--badge-height` PR stack trigger
  (`[Layers] 12/12`), use a `--toggle-chevron-size` `layers` icon—an exact `2:1`
  downscale of Lucide’s `24×24` grid, giving even vertical symmetry inside the inner box
  with no new size token.
- **D3 — Semantic corner radius and branch-chip exception:** Badges, tags, and buttons
  follow square (`--radius-chrome`) for static/structural items (including non-clickable
  GitHub PR labels, `Required`, and topic tags) and rounded (`--radius-tag`, or
  `--radius-pill` for filter pills) for clickable items.
  Branch/ref chips (`.git-ref`) are an explicit exception: they keep their distinct
  visual identity (`--radius-tag`, bold) everywhere since they are normally clickable
  and recognized as refs.
- **D4 — Generated icon catalog tables:** `docs/design-system-icons.md` keeps its
  hand-authored prose sections while its inventory tables are deterministically
  generated from SoftSchema-validated `src/metabrowser/data/icons/icon-catalog.yaml`
  between `<!-- BEGIN/END GENERATED ICON TABLES -->` markers, enforced by
  `tests/test_icon_catalog.py` and `make lint-check`.
- **D5 — Solid-inverse branch chips everywhere (`mb-ryee`):** Drop the trunk-only
  solid-inverse distinction and draw every `.git-ref` chip with the solid-inverse fill
  (`background: var(--git-ref-ink); color: var(--git-ref-bg);`). Keep `.git-ref-head` as
  an additive outer outline ring.
  Keep `is_trunk` as factual server metadata on `/api/git/*`.
- **D6 — Two-line branch action menu header (`mb-8us2`):** Stack the branch action menu
  header onto two lines with the muted ref kind (`.git-ref-menu-kind`) above the
  primary-ink branch or tag name (`.git-ref-menu-name`).
- **D7 — Natural-width PR state and readiness badges (`mb-r0vi`):** Size PR state
  (`Open`) and readiness (`Checks failing`) badges naturally to their label and glyph,
  with no invisible sizer elements stretching shorter labels.

## References

- [Design System](../../../design-system.md)
- [Icon Catalog](../../../design-system-icons.md)
- [Git History Interface Architecture](../../architecture/arch-interface-git-history.md)
- [Browser Shell Architecture](../../architecture/arch-browser-shell.md)
- [SoftSchema Collection Format](../../architecture/arch-collection-format.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
