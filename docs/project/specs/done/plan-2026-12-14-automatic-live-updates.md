# Feature: Automatic Live Updates by Construction

**Date:** 2026-12-14

**Author:** Joshua Levy, with Antigravity

**Status:** Implemented

## Overview

Every live or refreshed view in Metabrowser updates automatically in place while
preserving the reader’s scroll anchor, selection, focus, and expanded state.
Most surfaces already follow this contract: the local Files tree, the Pulls catalog
list, PR metadata and checks, and the single-PR Changes and Docs tabs (which auto-follow
a newer head or moved base and leave a quiet note with a link back).

Four surfaces still withhold ready updates behind manual confirmation buttons:

1. The **PR changed-files tree** (`pull-files-tree.js`, `pull-files-view.js`), which
   withholds any file-list update arriving more than `LATE_ROWS_MS` (500 ms) after input
   behind a floating `"Show N more files"` or `"Show the updated list…"` button.
2. The **Stack Overview page** (`stack-page.js`), which switches from auto-adopting to
   an `"offer"` notice once the reader interacts with the page, diverging from single-PR
   Changes.
3. The **Commits tab** (`git-panel.js`), which stops paginating and shows
   `"History changed since this list loaded."` with a `Refresh` button when Git refs
   move mid-walk.
4. The **Live Data Table** (`table-model.js`, `table-view.js`), which withholds rows
   arriving above the first visible row behind a toolbar `"N new rows"` offer button
   even though `drawTable(kept)` already restores scroll position by anchor key.

This plan removes all four withheld-update paths and replaces them with a
consistency-by-construction architecture: shared SDK primitives for live comparison
resolution and scroll-anchored DOM updates, one design-system rule with a closed
three-exception list, and a structural design-vocabulary test that prevents future views
from reintroducing withheld-update heuristics.

## Goals

- **Automatic in-place updates by default.** Every live or refreshed list, tree, table,
  and comparison view applies new data automatically without requiring a click.
- **No viewport jump, lost focus, or collapsed state.** Updates preserve scroll position
  by anchor, active selection, keyboard focus, and expanded folders, and mark newly
  arrived or changed rows with `highlightChange`.
- **Consistency by construction.** Shared SDK primitives make automatic scroll-anchored
  updates and unified comparison-following the path of least resistance, and make
  `"offer"` unreachable unless the reader explicitly pinned an earlier target.
- **Closed, enforced exception list.** Manual confirmation exists only for three named
  cases: an explicit user pin or backtrack, an explicit user pause, or a hard
  boundary/failure (`Reload page` on a server revision switch, `Retry` on a failed
  fetch). A structural test in `tests/test_design_vocabulary.py` enforces this boundary
  across all browser scripts.

## Non-Goals

- Removing bounded pagination or DOM-size caps for large lists (such as large-folder
  `"Show N more (M total)"` batching in `app.js` or Event Log `"Show more (N left)"`
  paging in `event-log-views.js`). Those control initial DOM size, not deferred live
  refreshes.
- Changing explicit user-pin confirmation (`Switch` when a branch moves past a pinned
  commit SHA in `source-freshness.js`, or offering a newer diff after the reader
  explicitly clicked back to an earlier comparison in `pull-page.js` and
  `stack-page.js`).
- Changing the explicit `Live`/`Paused` toggle in `table-view.js` or the
  server-revision-switch `Reload page` notice in `source-freshness.js` and
  `source-ref-selector.js`.
- Bumping `PLUGIN_SDK_VERSION` (all new SDK helpers are additive).

## Background

The PR changed-files tree added `LATE_ROWS_MS = 500` to satisfy Chrome’s 500 ms CLS
input-exclusion window by refusing to grow a drawn tree without recent user input.
In practice, GitHub API refreshes routinely take 1–5 seconds, so the 500 ms cutoff fires
on almost every refresh and floats `"Show N more files"` directly over folder rows in
the navigation column.

The remaining three surfaces accumulated separate local heuristics for the same
underlying concern—fear of shifting content under a reader:

- `stack-page.js` invented a local `interacted` flag in `answerAction` instead of
  sharing the `follow`-with-backtrack rule used by `pull-page.js`.
- `git-panel.js` already has `refreshHistory({ inPlace: true, selectedId })` with
  `placeOnScreen()` and `returnToPlace()`, yet treated `history_stale` (HTTP 409) as a
  terminal notice instead of running an automatic bounded in-place refresh.
- `table-view.js` already restores `scroller.scrollTop` to
  `anchor * rowHeight + kept.offset` inside `drawTable(kept)`, yet `liveMerge` still
  stripped rows above `anchor` into an `offered` counter for a toolbar `"N new rows"`
  button.

Fixing each surface ad hoc would leave the codebase open to the next view inventing
another timer or `"offer"` button.
Single-sourcing the policy in the SDK and guarding it in
`tests/test_design_vocabulary.py` closes that loop.

## Design

### Approach

Three interlocking layers guarantee consistency by construction:

1. **Shared SDK primitives (`static/plugin-sdk-views.js`, typed in `static/types.d.ts`
   and documented in `docs/plugin-sdk-reference.md`).**
   - `resolveLiveComparison(input)`: Pure decision function shared by comparison
     surfaces (`pull-page.js` and `stack-page.js`). Takes
     `{ drawnKey, nextKey, equivalent, pending, pinned, kept }` and returns
     `"wait" | "show" | "keep" | "hold" | "follow" | "offer"`. By construction,
     `"offer"` is returned **only** when `pinned === true`. Any settled, unpinned
     comparison change returns `"follow"`. No timer or `interacted` gate exists in the
     contract.
   - `preserveScrollAnchor(scroller, anchor, mutate)`: Captures the first visible
     anchored element’s viewport top before `mutate()` patches rows, then adjusts
     `scroller.scrollTop` by the measured delta so rows at or below the anchor stay
     fixed on screen while rows arrive or leave above it.
   - `anchoredScrollTop({ anchorIndex, rowHeight, offset, fallbackTop })`: Computes the
     scroll position that keeps a virtualized fixed-height row at its previous viewport
     offset when rows insert or remove above it.

2. **Four surface updates.**
   - **PR changed-files tree (`pull-files-tree.js`, `pull-files-view.js`,
     `github/styles.css`):**
     - Remove `LATE_ROWS_MS`, `withheld`, `offer`, `offerFloats`, `reveal()`, `lateRows`
       hold telemetry, the floating `.github-pull-files-offer-floating` button, and
       `lastInput` wiring from the tree controller and view.
     - Keep `FILES_OPEN_HOLD_MS` solely for the initial cold-open hold before any rows
       paint (Case 2 loading chrome, never withholding updates to drawn rows).
     - Apply every arriving file list immediately via `take()` / `rebuild()`, preserving
       expanded folders, selection, and anchor settlement.
     - In `pull-files-view.js`, use `preserveScrollAnchor` on `host.scrollRoot` when
       updating a scrolled tree whose rows above the viewport change height, and call
       `highlightChange` on newly arrived or stat-changed visible rows.
   - **Stack Overview (`stack-page.js`, `github/styles.css`):**
     - Delegate `answerAction` to `resolveLiveComparison` so Stack Overview follows the
       same rule as single-PR Changes (`pull-page.js`).
     - Remove the `interacted` gate that withheld ready stack comparisons.
       Keep `"hold"` only while member fetches are still actively in flight and the
       server still retains the drawn pair, so the page does not repaint twice
       mid-refresh; once settled, auto-adopt (`"follow"`).
     - Record the replaced comparison (`followed`) and render a quiet, non-blocking info
       note naming what changed (reusing `changeText`), with a
       `"Show earlier comparison"` action when the server retained the prior pair.
     - Only when the reader explicitly clicks `"Show earlier comparison"`
       (`pinned = true`) does `resolveLiveComparison` return `"offer"` with
       `"Show the new comparison"`—identical to `pull-page.js`.
   - **Commits tab (`git-panel.js`):**
     - When `loadPage` encounters `failure === "stale"` (refs moved since the walk
       started), automatically trigger an in-place refresh
       (`refreshHistory({ inPlace: true, selectedId: state.selectedId, supersede: true })`)
       instead of halting on `"History changed since this list loaded."`.
     - Bound consecutive automatic stale recoveries with a named constant
       (`MAX_STALE_AUTO_REFRESHES = 2`, reset on any successful continuation page load,
       completed walk, or explicit refresh) so a repository mutating faster than a
       single walk can complete falls back cleanly to a retryable notice rather than
       spinning forever.
     - Keep `placeOnScreen()` and `returnToPlace()` so the reader’s selected commit and
       scroll offset survive the automatic refresh.
   - **Live Data Table (`table-model.js`, `table-view.js`, `table/styles.css`):**
     - Remove `offered`, `accept`, `offer` button, `drawOffer`, `.table-offer`, and
       `offerAnnounced`.
     - Simplify `liveMerge` so every new or changed row in `after` is merged directly
       into `rows` and reported in `arrived`/`changed`, and compute the surviving scroll
       anchor key (falling back to the first surviving row at or after `anchor` if the
       exact anchor row was deleted).
     - Use `anchoredScrollTop` inside `drawTable(kept)` so rows inserted above the
       viewport adjust `scroller.scrollTop` automatically without moving the visible
       rows under the reader.
       When scrolled to the top (`scrollTop <= 0`), keep `scrollTop = 0` so newly
       arrived top rows are immediately visible and flash.
     - Preserve the explicit `Live`/`Paused` pill untouched.

3. **Documentation and structural gate.**
   - Document the **Automatic Live Updates** rule and its closed three-exception list in
     `docs/design-system.md`.
   - Update `docs/project/architecture/arch-plugin-github-interface.md`,
     `docs/project/architecture/arch-plugin-github.md`,
     `docs/reference-plugin-github.md`, `docs/reference-git-history.md`, and
     `docs/plugin-sdk-reference.md`.
   - Add a structural test in `tests/test_design_vocabulary.py` asserting that:
     - Both `pull-page.js` and `stack-page.js` delegate comparison update decisions to
       `resolveLiveComparison`.
     - No browser script under `src/metabrowser/static/` or
       `src/metabrowser/builtin_plugins/` contains withheld-update offer markers
       (`LATE_ROWS`, `offerFloats`, `table-offer`, `"Show … more files"`,
       `"Show the updated list"`, `"History changed since this list loaded"`).
     - Every `"offer"` action, `"Reload page"` notice, and `"Paused"` live-update
       control across browser scripts belongs to the closed three-exception set.
   - Add a CLI changelog fragment in `changelog.d/`.

### Components

- `src/metabrowser/static/plugin-sdk-views.js` and `src/metabrowser/static/types.d.ts`:
  Shared `resolveLiveComparison`, `preserveScrollAnchor`, and `anchoredScrollTop` SDK
  helpers.
- `src/metabrowser/builtin_plugins/github/pull-files-tree.js`, `pull-files-view.js`,
  `pulls-panel.js`, `styles.css`: Automatic PR changed-files tree updates with scroll
  anchoring and `highlightChange`.
- `src/metabrowser/builtin_plugins/github/pull-page.js` and `stack-page.js`: Unified
  comparison-following via `resolveLiveComparison`, with quiet change note and
  backtrack-to-pin support.
- `src/metabrowser/static/git-panel.js`: Bounded automatic in-place refresh on
  `history_stale`.
- `src/metabrowser/builtin_plugins/table/table-model.js`, `table-view.js`, `styles.css`:
  Direct merge of rows above the viewport with `anchoredScrollTop` compensation.
- `tests/test_design_vocabulary.py`, browserless DOM sessions (`tests/dom/*`), pytest
  suites, and golden transcripts (`tests/golden/*`).

### API Changes

Additive `window.metabrowser` SDK methods (no `PLUGIN_SDK_VERSION` bump):

- `resolveLiveComparison(input)`
- `preserveScrollAnchor(scroller, readAnchor, mutate)`
- `anchoredScrollTop(input)`

No HTTP route schemas change.
`pull_stack_retained.py` continues retaining recent stack pairs so a reader who clicks
`"Show earlier comparison"` can view the prior comparison cleanly.

## Implementation Plan

### Phase 1: Automatic Live Updates and Structural Guardrails

One PR covers the full policy, shared primitives, all four surfaces, documentation, and
verification:

- [x] Add `resolveLiveComparison`, `preserveScrollAnchor`, and `anchoredScrollTop` to
  `plugin-sdk-views.js` and `types.d.ts`, with unit tests.
- [x] Remove `LATE_ROWS_MS` and withheld-offer state from `pull-files-tree.js` and
  `pull-files-view.js`; add scroll-anchor preservation and `highlightChange`; update DOM
  tests and goldens.
- [x] Migrate `pull-page.js` (`filesAction`) and `stack-page.js` (`answerAction`) onto
  `resolveLiveComparison`; make Stack Overview auto-follow with a quiet change note and
  optional backtrack pin; update DOM tests and goldens.
- [x] Replace the terminal `"History changed since this list loaded."` stop in
  `git-panel.js` with bounded automatic in-place refresh (`MAX_STALE_AUTO_REFRESHES`);
  update `git-panel-behavior.js` and tests.
- [x] Remove the `"N new rows"` above-viewport offer from `table-model.js` and
  `table-view.js`; auto-merge all rows with `anchoredScrollTop` scroll preservation;
  update table sessions and goldens.
- [x] Update design system, architecture, SDK reference, user reference docs, and
  `changelog.d/`; add the structural gate in `tests/test_design_vocabulary.py`; run
  `make verify`.

### Phase 2: Post-Merge Ordering and Lifecycle Hardening (Review D)

Follow-up hardening addressing Review D findings (`D1`–`D8`):

- [x] Add `createMountClaim()` and `transitionLiveComparison(state, event)` to
  `plugin-sdk-views.js` and `types.d.ts`, wired into both `pull-page.js` and
  `stack-page.js` so render ownership and comparison state/history/controls stay
  consistent by construction (`D2`, `D6`).
- [x] Bind Git history stale recovery (`static/git-panel.js`) to one finite retry budget
  and saved target place so intermediate replay pages never replenish
  `MAX_STALE_AUTO_REFRESHES` (`D1`).
- [x] Preserve stack Guided Review step identity across compatible revisions and reuse
  `keepPlace` plus focus restoration for stack Changes/Docs auto-follow (`D3`).
- [x] Guard `pull-files-tree.js` `POST` acknowledgments with a per-visit accepted-read
  revision so delayed `202` replies never erase a newer `GET` snapshot (`D4`).
- [x] Scope `createStackController` conditional `ETag` validators by request route
  (`since`) and make `"Show earlier comparison"` provisional until retention is
  confirmed (`D5`).
- [x] Let the Live Data Table scheduler own pause, dirty state, and commit permission so
  `Pause` cancels queued timers and invalidates in-flight live reads while keeping
  explicit manual refresh independent (`D7`).
- [x] Keep `test_live_updates_follow_automatically_by_construction` narrow for retired
  UI markers and SDK wiring while enforcing behavioral guarantees through executable DOM
  and Chrome tests (`D8`).

## Testing Strategy

- **Unit and browserless DOM sessions:** Update and expand
  `github-pull-files-tree-session.js`, `github-pull-files-opening-behavior.js`,
  `github-pull-files-lifecycle-behavior.js`, `github-pulls-stack-files-session.js`,
  `github-stack-page-session.js`, `github-pull-changes-follow-behavior.js`,
  `git-panel-behavior.js`, and `table-view-session.js` to assert the automatic-update
  invariants (updates arriving >500 ms after input or after interaction apply
  immediately without a click; scroll anchor, selection, focus, and expanded folders
  survive; explicit user backtrack pins still offer).
- **Golden transcripts:** Update affected tryscript goldens
  (`cli-ui-github-pull-files-tree.tryscript.md`,
  `cli-ui-github-pulls-stack-files.tryscript.md`,
  `cli-ui-github-stack-page.tryscript.md`, and any table goldens) and inspect every diff
  as a deliberate behavioral change.
- **Structural guardrail:** `tests/test_design_vocabulary.py` verifies single-sourced
  `resolveLiveComparison` usage and absence of withheld-update patterns across all
  browser scripts.
- **Full verification gate:** `make format`, `make lint-check`, and `make verify`
  (including Biome, TypeScript `checkJs`, Ruff, BasedPyright, pytest, parity checks, and
  Chrome tests).

## Rollout Plan

Ship as a single reviewed PR targeting `main` with a `changelog.d/` fragment describing
automatic in-place updates across PR file trees, Stack Overview, Commits history, and
Live Data Tables.

## Open Questions

None.

## References

- [Design System](../../../design-system.md)
- [GitHub Plugin Interface Architecture](../../architecture/arch-plugin-github-interface.md)
- [Plugin SDK Reference](../../../plugin-sdk-reference.md)
- [Development Workflow — Correct by Construction](../../../dev-workflow.md#correct-by-construction)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
