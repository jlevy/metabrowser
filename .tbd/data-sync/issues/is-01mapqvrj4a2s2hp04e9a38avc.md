---
type: is
id: is-01mapqvrj4a2s2hp04e9a38avc
title: "Handoff: Complete GitHub Issues & PR Parity stacks (#1205, #1217, #1221) — fix PRs #1202-#1220, verify UI/CI, and land"
kind: task
status: closed
priority: 0
version: 5
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels:
  - handoff
dependencies: []
parent_id: is-01mamkmd3m7wsbmp0zwep1gmgx
review: null
created_at: 2026-12-25T13:57:18.019Z
updated_at: 2026-12-26T05:44:56.446Z
closed_at: 2026-12-26T05:44:56.446Z
close_reason: "Merged to main in Stack #1221 (#1218-#1220, merge commit c6a991c); all three GitHub Issues & PR Parity stacks (#1205, #1217, #1221) landed on main; deferred follow-ups remain open in mb-14z0, mb-03dc, mb-1w9n"
resolution: null
duplicate_of: null
---
## Task
Finish addressing Round-1 formal review findings and user-reported UI/design-system bugs across the remaining 11 PRs (#1202-#1220) of the 3 GitHub Issues & PR Parity formal stacks (#1205, #1217, #1221), verify live UX + Chrome/golden/CI gates, run Round-2 verification reviews, and land all 3 stacks cleanly to `main`.

## Spec & References
- **Active Spec:** `docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md`
- **Master Epic:** `mb-hbtv` (`in_progress`)
- **Stack Epics:** `mb-07ky` (Stack #1205: #1200-#1204), `mb-vwkd` (Stack #1217: #1212-#1216), `mb-iny2` (Stack #1221: #1218-#1220)
- **Standing Policy Grants (on `origin/main` `387945585`):** `github-workflows: granted`, `github-editing: granted`, `github-merge: autonomous`, `github-stacked-prs: granted`, `subagents: granted`, `pr-review-requirements: standard`.
- **Mandatory CI Rule (merged in PR #1226, `AGENTS.md` `## Git`):** Never stop, ask for routine confirmation, or hand off while CI is failing, cancelled, or conflicting with `main` on any PR or stack you own.

## Worktree, Branch, & Formal Stacks
- **Worktree:** `/Users/levy/.gemini/antigravity/worktrees/metabrowser/github_issues_tab_parity`
- **Checked-out tip:** `stack/issues-p3-3-conversation-commits-and-vocabulary` (`e27d19b60`), clean working tree.
- **Base `origin/main`:** `387945585` (includes PR #1226 + PR #1224 design-system updates). All 13 branches rebased linearly with ZERO conflicts.
- **All 41 independent strong-tier formal GitHub reviews** (`Review A/B/C/D`) are ALREADY published on GitHub (`gh pr view <N> --json reviews`).

### Already Completed & Pushed
- **PR #1226** (`mb-uz6p`): Merged into `origin/main` (`387945585`).
- **PR #1200** (`stack/issues-p1-1-spec-and-catalog-schema` @ `438b602b560794cd6ee8aa4546b3717a83444757`): Reviews A & C fixed, tested (`13/13`), pushed, `mb-x7m2` closed.
- **PR #1201** (`stack/issues-p1-2-catalog-refresh-and-routes` @ `23d3a491602227045eb6ec7f03d609b798bd6404`): Reviews A, B, C, D fixed (`C6` deferred to `mb-14z0`), tested (`64/64` + ruff + basedpyright + `public_hygiene`), pushed, `mb-mxzp` closed.

## Remaining Work — Walk Strictly Bottom-Up (#1202 -> #1220)
Every PR bead below has complete, self-contained technical notes (`tbd show <id>`). For each layer:
1. `git checkout <branch>` and `OLD=$(git rev-parse HEAD)`
2. Read `tbd show <bead-id>` + `gh pr view <N> --json reviews`
3. Fix all findings + add regression tests (remember: zero `PR #NNNN` refs in source/test files -> `devtools.public_hygiene`; after race fixes follow `docs/dev-workflow.md#after-fixing-a-race-bug`).
4. Run focused tests + lint, then `git commit --amend --no-edit`.
5. Propagate to all descendant layers in one command:
   `git checkout stack/issues-p3-3-conversation-commits-and-vocabulary && GIT_EDITOR=true git rebase --update-refs --onto <branch> "$OLD"`

### Layer-by-Layer Ownership & Priority User Bugs
1. **PR #1202** (`stack/issues-p1-3-keymap-shell-and-routing` @ `f1beb26dd`) — bead **`mb-7sez`**
   - Review A (`A1`–`A6`): release `issuePageHost` in `claimPreview`, `routeChanged()`, remove `#nav-metadata-<panelId>`, reload out of pinned revision, guard `init()` race, strict `isIssueAddress`, `page-labels.js`.
2. **PR #1203** (`stack/issues-p1-4-shared-list-ui-and-pulls-parity` @ `afb058e4c`) — beads **`mb-0a9r`**, **`mb-tqi5`** (P1), **`mb-ajcn`** (P1), **`mb-ecqn`** (P1), **`mb-v2cb`** (P1)
   - **User `mb-tqi5` (P1):** `"1 issue"` tally in `#nav-metadata-issues` has no left margin — `issues-panel.js:553-566` sets raw `host.metadata.textContent` instead of mounting `<p class="github-issues-status nav-metadata">` with `mb.countPartsNodes(...)` bold `.summary-number` numerals.
   - **User `mb-ajcn` (P1):** Issue icon misaligned with line 1 in nav panel — switch `.github-issues-row-top` from `flex` to `.github-pulls-heading`'s `grid` (`var(--tree-icon-slot) minmax(0, 1fr)` + `height: 1lh` on `.github-issue-state-icon`).
   - **User `mb-ecqn` (P1):** Replace `.tab-bar` in `#nav-toolbar-issues` with `mb.filterControls.groupHtml(...)` (`Show [Open] [Closed] [All]`); upgrade `.github-issues-row` to borderless `<a href="/issue/N">` rows matching Pulls; align static pills (`.github-label-overflow`, `.github-issue-type-pill`, `.github-review-decision-pill`) to `--radius-chrome`/`--compact-chip-height`; fix `/issues` & `/pulls` double horizontal padding / 12px toolbar inset.
   - **User `mb-v2cb` (P1):** Add structural design-vocabulary gates in `tests/test_design_vocabulary.py` AND extend `tests/dom/nav-metadata-chrome.mjs` to assert Issues tab toolbar, metadata inset/bold numerals, and line-1 icon alignment.
   - Plus Reviews A–D (`A1`–`A10`, `B1`, `C1`–`C3`, `D1`–`D2`).
3. **PR #1204** (`stack/issues-p1-5-search-pulse-and-updates` @ `ea71d7b57`) — bead **`mb-elra`**
   - Reviews A, C (`C1/A4` Blocker cache token in `activity.py`, `A1/C2` `has_issues_enabled` in `mode=quick`, `A2` `_window_validity_bounds`, `A5/A6/C3`).
4. **PR #1212** (`stack/issues-p2-1-records-and-timelines` @ `fdb0361d3`) — bead **`mb-20v3`**
   - **KNOWN CI FAILURE FIX (`A1` Blocker):** `tests/golden/cli-api-shell.tryscript.md` is 2,011 lines (> 2,000-line golden budget, failing `lint` and `unit 3/5` on `#1212` & `#1213`). Split/trim directly on `#1212` and verify `python -m devtools.check_goldens`!
   - Plus Reviews A–D (`A2`–`A7`, `B1`–`B3`, `C1`–`C6`, `D1`–`D2`).
5. **PR #1213** (`stack/issues-p2-2-shared-conversation-and-rail` @ `f16a85719`) — bead **`mb-hph3`** (+ `mb-ecqn`)
   - Reviews A–D (`A1/C1` Blocker `ReviewThreadState` wire match, `A2/C2` Blocker 11 wire field names in `renderTimelineEventRow` + Python->JS schema test, `B1` XSS internal `href` check, `B2` O(N) fence parser, `A6` `mb.ownDelegate(copyBtn)`, `mb-ecqn` delete duplicate `.github-milestone-pill`/`.github-issue-type-pill` CSS + `.github-rail-label` + align `.github-team-mention`/`.github-reaction-pill`).
6. **PR #1214** (`stack/issues-p2-3-issue-page-and-pr-detail-parity` @ `f54679a43`) — beads **`mb-ckn0`**, **USER P0 `mb-374x`**, **`mb-ecqn`**
   - **USER P0 BLOCKER `mb-374x` (`A1/C1/A8`):** Clicking issue `#1187` showed `"This issue has not been fetched yet. [Fetch issue]"` and clicking it showed `"The refresh could not be started."` Fix: (1) `issue-page.js:730-732` sends boolean `held: opts.held` to `POST issue-refresh` (HTTP 400 from `issue_route.py:451-456` — ONLY send 64-hex `record_revision` string or omit); (2) auto-trigger `POST issue-refresh` immediately on `state === "absent"` (matching `pull-page.js`); (3) paint known catalog summary + loading skeleton on cold open; (4) wire visible-first `POST /api/plugin/github/issues-prefetch` in `issues-panel.js` & `issues-page.js`; (5) expose `refresh()` on view handle.
   - **User `mb-ecqn`:** Remove `.page-reading-column` from `.github-detail-shell` (`issue-page.js:888`, put reading measure on `.github-detail-main`) so `@container (min-width: 68rem)` 15rem right-hand rail expands on wide panes.
   - Plus Reviews A–D (`A2/C2` Blocker `commentMeta` keys `"comment:<id>"`/`"review:<id>"`, `A3`–`A10`, `B1`, `C3`–`C5`, `D1`–`D2`).
7. **PR #1215** (`stack/issues-p2-4-cross-links-previews-and-contributors` @ `b00f422c6`) — bead **`mb-8zx6`**
   - Reviews A–B (`B1/A1` Blocker/High rewrite `autolink_github_references` as O(N) CommonMark-aware scanner, `A2`–`A6`, `B2`–`B3`).
8. **PR #1216** (`stack/issues-p2-5-url-reduction-cli-and-macos-contract` @ `4f8bef009`) — bead **`mb-nk6p`**
   - Reviews A–B (`A1`–`A5`).
9. **PR #1218** (`stack/issues-p3-1-pr-commits-backend-and-routing` @ `a78e2fcf7`) — bead **`mb-0qbs`**
   - Reviews A–D (`A1/C6` Blocker `GhError` handling & failure cooldown, `C1/A6/B3` Blocker ETag 304 pagination & reader/source checks, `B1/A9/C5` NUL-framed `git log`, `A2/C3` >250 commits + merge `--numstat` + root commit, `A3` don't clobber PR manifest, `B2/A4`, `A5/B4`, `C2/A7` `WeakKeyDictionary` job tracking, `C4`, `D1/D2/A8/C7`).
10. **PR #1219** (`stack/issues-p3-2-pr-commits-tab-ui` @ `90a16c0f4`) — bead **`mb-3ra3`** (+ `mb-ecqn`)
    - Reviews A–D (`A1` Blocker commit-scoped `rendered_route`/`image_route`, `A2/C1` Blocker `"pass"|"fail"|"pending"|"neutral"`, `A3`–`A9`, `B1`, `C2`–`C4`, `D1`–`D2`, `mb-ecqn` `.github-commit-checks-pill`/`.github-commit-verified-pill` tokens).
11. **PR #1220** (`stack/issues-p3-3-conversation-commits-and-vocabulary` @ `e27d19b60`) — bead **`mb-xfzx`**
    - Reviews A–D + Whole-Stack Assessment (`A1/D2` git-panel hover card avatars, `B1` pin avatar URLs to `https://avatars.githubusercontent.com/...`, `A2/C1/C2`, `A3/D1/A5/A9`).

## Final Verification, Review Round 2, & Landing Gate
1. On `#1220` tip: run `make format && make lint-check`, Chrome tests (`tests/test_nav_metadata_chrome.py`, `tests/test_github_pull_header_chrome.py`, `tests/test_github_pull_timeline_chrome.py`, `tests/test_github_pull_avatar_repaint.py`, `tests/test_design_vocabulary.py`, `tests/test_icon_catalog.py`), and `make test-goldens`.
2. Rebase onto latest `origin/main` if `main` moved.
3. Push all updated branches in ONE `caffeinate -i git push --force-with-lease origin ...` command.
4. Watch CI until ALL 13 PRs pass `CI/ci-ok` GREEN.
5. Post marked disposition replies (`<!-- tbd:dispositions v=1 review=<A|B|C|D> head=<40-hex> -->`) via single-purpose `gh pr comment` on `#1202`–`#1220` (note: check if `#1200` and `#1201` dispositions are already posted before posting duplicates).
6. Run verification review Round 2 per `tbd shortcut review-and-merge-prs` on PRs where Blockers/Highs were fixed.
7. Start `uv --config-file "$PWD/uv.toml" run --frozen metab serve .` on fixed `#1220` tip and visually verify `/issues`, `/issue/<n>` (e.g. `#1187` auto-fetching immediately with zero dead screen), `/pulls`, and `/pull/<n>/commits` in Chrome.
8. Close all addressed beads (`mb-7sez`, `mb-0a9r`, `mb-elra`, `mb-20v3`, `mb-hph3`, `mb-ckn0`, `mb-8zx6`, `mb-nk6p`, `mb-0qbs`, `mb-3ra3`, `mb-xfzx`, `mb-374x`, `mb-tqi5`, `mb-ajcn`, `mb-ecqn`, `mb-v2cb`, `mb-5yjn`), run `tbd sync`, and merge stacks bottom-up (`#1205` -> `#1217` -> `#1221`) once green `ci-ok`, clean merge-tree, and round-2 verification pass.

## Non-Obvious Setup & Tips
- Always invoke Python through `uv --config-file "$PWD/uv.toml" run --frozen ...` (never raw `python`/`pip`).
- Always wrap long pushes/pytest runs with `caffeinate -i`.
- Use single-purpose `gh` commands for every GitHub mutation.
- Local copies of all 41 Round-1 review markdown files also exist at `/Users/levy/.gemini/antigravity/brain/0f543927-e879-401c-9376-0991a07d086b/scratch/reviews/` (canonical source is GitHub PR reviews).

## Notes

Exact pushed 40-hex SHAs on origin/main 387945585 (2026-12-25):
- #1200 (FIXED): 984b8385d6f3c2905e0d19b6fb81df632523fbae stack/issues-p1-1-spec-and-catalog-schema
- #1201 (FIXED): 67d8cb54c7655aa29d552f929b0c3548da22ebc7 stack/issues-p1-2-catalog-refresh-and-routes
- #1202 (mb-7sez): d69eb294d0a708a6aaeb01cbe077f913ff22d689 stack/issues-p1-3-keymap-shell-and-routing
- #1203 (mb-0a9r + mb-tqi5/mb-ajcn/mb-ecqn/mb-v2cb): 04b5bd7b0455e033dfbcfcab279b7250d5aa0830 stack/issues-p1-4-shared-list-ui-and-pulls-parity
- #1204 (mb-elra): 43fae91ec4d7c4217c228e1020043c4c37f67c7a stack/issues-p1-5-search-pulse-and-updates
- #1212 (mb-20v3 + CI 2000-line golden): 6cf87b106d6c9c7490d2b81907c533c3b43c32b0 stack/issues-p2-1-records-and-timelines
- #1213 (mb-hph3): d4c3f6aad2396daa10cfb87e60c895172b785abc stack/issues-p2-2-shared-conversation-and-rail
- #1214 (mb-ckn0 + USER P0 mb-374x): e29c84a4a0eb27ac1dead07dda81d523564c0574 stack/issues-p2-3-issue-page-and-pr-detail-parity
- #1215 (mb-8zx6): 71351f5f9e9f51445a1133ddd176cba88fb7dc70 stack/issues-p2-4-cross-links-previews-and-contributors
- #1216 (mb-nk6p): fbc193791eda6aed130355a429d631adf5d1d062 stack/issues-p2-5-url-reduction-cli-and-macos-contract
- #1218 (mb-0qbs): 28f2ff8f93e937bcc29a6a51654409963ba61cef stack/issues-p3-1-pr-commits-backend-and-routing
- #1219 (mb-3ra3): c790b5ca5438f75628f42551db061c4c31ab724c stack/issues-p3-2-pr-commits-tab-ui
- #1220 (mb-xfzx): 92750dec5d8d8cbc7600a408c5d3c7be0cca80d5 stack/issues-p3-3-conversation-commits-and-vocabulary
