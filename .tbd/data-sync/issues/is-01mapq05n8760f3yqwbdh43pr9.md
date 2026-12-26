---
type: is
id: is-01mapq05n8760f3yqwbdh43pr9
title: "Address PR #1203 reviews A, B, C, D + UI beads (shared list UI & Issues panel)"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gv981qj12njsytmqckv4s
review: null
created_at: 2026-12-25T13:42:13.927Z
updated_at: 2026-12-26T05:26:13.972Z
closed_at: 2026-12-26T05:26:13.972Z
close_reason: "Merged to main in Stack #1205 (#1200-#1204, merge commit 5ab513f274173d28dcd39cd5fe971477f7abd64e)"
resolution: null
duplicate_of: null
---

## Notes

PR #1203 (stack/issues-p1-4-shared-list-ui-and-pulls-parity @ de3fd01d3). Owns user UI/design-system beads mb-tqi5, mb-ajcn, mb-ecqn, mb-v2cb AND formal GitHub Reviews A, B, C, D on PR #1203. Fix:
- User mb-tqi5 (P1): Mount <p class="github-issues-status nav-metadata"> inside host.metadata in issues-panel.js (never host.metadata.textContent = ...); format numerals with mb.countPartsNodes(...) bold .summary-number.
- User mb-ajcn (P1): Align .github-issues-row icon to line 1 with display:grid; grid-template-columns: var(--tree-icon-slot) minmax(0,1fr); align-items:start; column-gap: var(--github-pull-row-gap) and height:1lh on .github-issue-state-icon (matching .github-pulls-heading).
- User mb-ecqn (P1): Replace .tab-bar in #nav-toolbar-issues with mb.filterControls.groupHtml({key:"issues-filter",select:"one",layout:"joined",label:"Show",...}) inside .github-pulls-filters.nav-toolbar-row; upgrade .github-issues-row to borderless <a href="/issue/N"> with .selected + 2px --accent left bar + --nav-font-size + :focus-visible; unify static compact pills (.github-label-overflow, .github-issue-type-pill, .github-review-decision-pill) to --radius-chrome/--compact-chip-height/--compact-chip-padding-inline/--chip-border/--git-ref-font-size; fix double horizontal gutter / 12px toolbar misalignment on /issues and /pulls (.github-pulls-page inside .content-body vs .view-header/.mb-object-row--wide-row/.github-list-toolbar).
- User mb-v2cb (P1): Add structural checks to tests/test_design_vocabulary.py (no raw metadata.textContent on nav-metadata-band, no .tab-bar in nav-toolbar, all static pills use --radius-chrome + compact chip tokens, zero duplicate pill rules) and extend tests/dom/nav-metadata-chrome.mjs to assert Issues tab toolbar, metadata band inset/bold numerals, and line-1 icon alignment.
- Review findings A1-A10/B1/C1-C3/D1-D2: mountListToolbar once in pulls-page.js (A1/C2); full ListQueryState in pulls-page.js popstate (A2); distinct refresh-part key "issues-page" (A3); live density toggle + memo key (A4); clear loadingMore=false on supersede + handle HTTP 409 catalog_stale by reloading page 1 on Issues & Pulls (A5/C1 Blocker — race audit); REFRESH_OUTCOME_POLICIES in issues-panel.js (A6); preserve loaded rows limit=max(WINDOW_ROWS,rows.length) on 1.5s backfill polls (C3); reconcile sidebar issue rows in place preserving DOM/avatars/focus, pause ageTimer while hidden, skip noteListedIssues on filtered queries, short-circuit facets ref equality, fix O(N^2) objectsByNumber (A8/D1/D2); safe internal href validation before location.assign (B1); renderEmpty + Clear filters + cloneGlyph (A9/A10); Phase 1 /issue/<n> fallback if issue view unregistered (A7).
Verify: pytest -q tests/test_github_issues_page_session.py tests/test_github_pulls_page_session.py tests/test_design_vocabulary.py tests/test_nav_metadata_chrome.py tests/test_reader_messages.py.
