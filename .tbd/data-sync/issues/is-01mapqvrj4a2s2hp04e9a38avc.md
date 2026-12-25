---
type: is
id: is-01mapqvrj4a2s2hp04e9a38avc
title: "Handoff: Complete GitHub Issues & PR Parity stacks (#1205, #1217, #1221) — fix PRs #1202-#1220, verify UI/CI, and land"
kind: task
status: open
priority: 0
version: 2
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels:
  - handoff
dependencies: []
parent_id: is-01mamkmd3m7wsbmp0zwep1gmgx
created_at: 2026-12-25T13:57:18.019Z
updated_at: 2026-12-25T13:58:31.068Z
---
## Current State (2026-12-25)

All 3 formal stacks (13 PRs: #1200-#1204, #1212-#1216, #1218-#1220) are cleanly rebased onto latest `origin/main` (`387945585`, including merged PR #1226 mandatory CI follow-up guidelines and PR #1224 design-system updates) with ZERO merge conflicts.

All **41 independent strong-tier formal GitHub reviews** (`Review A/B/C/D`) have ALREADY been published on GitHub across all 13 PRs (readable via `gh pr view <N> --json reviews`).

### Completed & Pushed
- **PR #1226** (`mb-uz6p`): Merged to `origin/main` (`387945585`).
- **PR #1200** (`stack/issues-p1-1-spec-and-catalog-schema`): All Review A & C findings fixed, tested (`13/13`), pushed, disposition comments posted, bead `mb-x7m2` closed.
- **PR #1201** (`stack/issues-p1-2-catalog-refresh-and-routes`): All Review A, B, C, D findings fixed (except C6 deferred to `mb-14z0`), tested (`64/64` + ruff + basedpyright + public_hygiene clean), pushed, disposition comments posted, bead `mb-mxzp` closed.

### Remaining Work (Walk Strictly Bottom-Up: #1202 -> #1220)
Worktree: `/Users/levy/.gemini/antigravity/worktrees/metabrowser/github_issues_tab_parity`
Checked out on tip: `stack/issues-p3-3-conversation-commits-and-vocabulary`.

For each PR layer below: checkout its branch, read its bead notes + published GitHub reviews (`gh pr view <N> --json reviews`), apply all fixes + regression tests, run focused tests + lint, `git commit --amend --no-edit`, then rebase descendant layers (`git rebase --update-refs --onto <updated-branch> <old-branch-sha> stack/issues-p3-3-conversation-commits-and-vocabulary`).

1. **PR #1202** (`stack/issues-p1-3-keymap-shell-and-routing`) — bead `mb-7sez`
2. **PR #1203** (`stack/issues-p1-4-shared-list-ui-and-pulls-parity`) — beads `mb-0a9r`, **`mb-tqi5`** (unindented `"1 issue"` tally), **`mb-ajcn`** (misaligned nav issue icon), **`mb-ecqn`** (sibling design-system fixes), **`mb-v2cb`** (structural + Chrome gates)
3. **PR #1204** (`stack/issues-p1-5-search-pulse-and-updates`) — bead `mb-elra`
4. **PR #1212** (`stack/issues-p2-1-records-and-timelines`) — bead `mb-20v3` (**includes CI fix:** trim/split `tests/golden/cli-api-shell.tryscript.md` under 2,000-line budget so #1212 and #1213 pass `lint` & `unit (3.13, 3/5)`)
5. **PR #1213** (`stack/issues-p2-2-shared-conversation-and-rail`) — bead `mb-hph3` (+ `mb-ecqn` duplicate pill/rail CSS)
6. **PR #1214** (`stack/issues-p2-3-issue-page-and-pr-detail-parity`) — beads `mb-ckn0`, **USER P0 `mb-374x`** (auto-fetch absent issues on open, fix boolean `held` HTTP 400 on `POST issue-refresh`, paint catalog summary + skeleton, wire visible-first `POST issues-prefetch`), + `mb-ecqn` (remove `.page-reading-column` from `.github-detail-shell`)
7. **PR #1215** (`stack/issues-p2-4-cross-links-previews-and-contributors`) — bead `mb-8zx6`
8. **PR #1216** (`stack/issues-p2-5-url-reduction-cli-and-macos-contract`) — bead `mb-nk6p`
9. **PR #1218** (`stack/issues-p3-1-pr-commits-backend-and-routing`) — bead `mb-0qbs`
10. **PR #1219** (`stack/issues-p3-2-pr-commits-tab-ui`) — bead `mb-3ra3` (+ `mb-ecqn` commit pill tokens)
11. **PR #1220** (`stack/issues-p3-3-conversation-commits-and-vocabulary`) — bead `mb-xfzx`

### Final Verification, Review Round 2, & Landing Checklist
- Run `make format && make lint-check`, targeted Chrome tests (`test_nav_metadata_chrome.py`, `test_github_pull_header_chrome.py`, `test_github_pull_timeline_chrome.py`, `test_github_pull_avatar_repaint.py`, `test_design_vocabulary.py`, `test_icon_catalog.py`), and `make test-goldens` on tip `#1220`.
- Rebase onto latest `origin/main` if `main` moved.
- Push all updated branches in ONE `caffeinate -i git push --force-with-lease origin ...` command.
- Watch GitHub CI until ALL 13 PRs pass `CI/ci-ok` GREEN (never stop while CI is red, cancelled, or conflicting — see `AGENTS.md` `## Git`).
- Post marked disposition comments (`<!-- tbd:dispositions v=1 review=<A|B|C|D> head=<40-hex> -->`) on `#1202`–`#1220` via single-purpose `gh pr comment`.
- Run verification review round 2 on PRs where Blockers/Highs were fixed per `tbd shortcut review-and-merge-prs` (`pr-review-requirements: standard`, `github-merge: autonomous`).
- Restart live `metab serve .` preview on fixed `#1220` tip and visually verify `/issues`, `/issue/<n>`, `/pulls`, `/pull/<n>/commits` in Chrome.
- Close all addressed beads + user beads (`mb-374x`, `mb-tqi5`, `mb-ajcn`, `mb-ecqn`, `mb-v2cb`), run `tbd sync`, and merge stacks bottom-up (`#1205` -> `#1217` -> `#1221`) once green `ci-ok`, clean merge-tree, and round-2 review pass!

## Notes

Exact pushed 40-hex SHAs on origin/main 387945585 (2026-12-25):
- #1200 (FIXED): 438b602b560794cd6ee8aa4546b3717a83444757 stack/issues-p1-1-spec-and-catalog-schema
- #1201 (FIXED): 23d3a491602227045eb6ec7f03d609b798bd6404 stack/issues-p1-2-catalog-refresh-and-routes
- #1202 (mb-7sez): f1beb26dd93d3436267e7eb6e074877b5055f5db stack/issues-p1-3-keymap-shell-and-routing
- #1203 (mb-0a9r + mb-tqi5/mb-ajcn/mb-ecqn/mb-v2cb): afb058e4cfa8d85f7f1d76e10ad3eeffb1ef9942 stack/issues-p1-4-shared-list-ui-and-pulls-parity
- #1204 (mb-elra): ea71d7b5767a4d13cc2851f0e3bc9c9d87dca7c3 stack/issues-p1-5-search-pulse-and-updates
- #1212 (mb-20v3 + CI 2000-line golden): fdb0361d3a6abe8a85bfdfea01b4551b9bce8616 stack/issues-p2-1-records-and-timelines
- #1213 (mb-hph3): f16a85719ade8e249bb44b8ce4af7edce84599f1 stack/issues-p2-2-shared-conversation-and-rail
- #1214 (mb-ckn0 + USER P0 mb-374x): f54679a43834bd4ac0e13d4a0d0ead578e75e858 stack/issues-p2-3-issue-page-and-pr-detail-parity
- #1215 (mb-8zx6): b00f422c611102407676dff60c11d548a7df27bc stack/issues-p2-4-cross-links-previews-and-contributors
- #1216 (mb-nk6p): 4f8bef009f0ea7c86b0c3328536f8be3ac2b81f6 stack/issues-p2-5-url-reduction-cli-and-macos-contract
- #1218 (mb-0qbs): a78e2fcf7fd5db04d5df5da6cd03d667845171f7 stack/issues-p3-1-pr-commits-backend-and-routing
- #1219 (mb-3ra3): 90a16c0f47368d31a463e7d1a3efc004d24ed3af stack/issues-p3-2-pr-commits-tab-ui
- #1220 (mb-xfzx): e27d19b608d623704969f287a960888153773949 stack/issues-p3-3-conversation-commits-and-vocabulary
