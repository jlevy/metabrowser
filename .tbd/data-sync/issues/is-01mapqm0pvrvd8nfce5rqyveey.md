---
type: is
id: is-01mapqm0pvrvd8nfce5rqyveey
title: "Phase 0B/0C: Fix Blocker and High offline and transient-failure bugs (R1-R6, R8, R12-R17, R19-R20, R33-R35)"
kind: bug
status: closed
priority: 0
version: 8
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1240
    at: 2026-12-26T10:40:07.364Z
delegate: antigravity-0b744282@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mapqm184e41mhntvvhwejk3h
parent_id: is-01mapqk9k1b4sm2axejd7c5jxj
hold: null
hold_until: null
review: null
created_at: 2026-12-25T13:53:04.217Z
updated_at: 2026-12-27T12:45:08.616Z
started_at: 2026-12-25T19:28:44.131Z
closed_at: 2026-12-27T12:45:08.616Z
close_reason: "Merged in Stack #1245 (PRs #1232, #1238, #1240, #1241, #1242, #1243, #1244; final merge commit 0da69c9dfb4efabc2ede914fd2f438077ba15e01)"
resolution: null
duplicate_of: null
---
Fix concrete verified Blocker/High offline and transient-failure defects using red-green TDD on the Phase 0A harness: R1 failTree wiping #tree-content; R2 stack-page.js offline/loop/blank body; R3 gh_account() offline double-spawn and network_error swallowing; R4 _fetch_atomically unconditional git remote prune; R5 overlay sweep_dangling_refs/own_boundary mutating before reachability check; R6 api_source_link + SourceLink.swift 404 misclassification on failed fetch; R8 StoreSession._follow missing _fetch_failed; R12 pull_prefetch _STOPS missing failed:github_unavailable and offline local-list fallback; R13 pulls-panel.js local warmers and row-lines.js pulsing; R14 pull-page.js offline gating/display/latches/1s spin; R15 pull-files-tree.js and pull-stacks.js offline gating; R16 rereadFiles/selectFile destructive eviction; R17 plugin-sdk.js _loadPlugin permanent poisoning; R19 source-freshness.js refreshNow/acceptOffer; R20 /api/index/progress dead 304; R33 standalone pulls-page.js lifecycle/refresh registration; R34 /api/updates cold-failure memoization bypass and PullRequestsUpdateSource failure/stale reporting; R35 pre-v6 offline catalog FTS5 search.

## Notes

Implemented on branch oo-02-blocker-high-fixes -> PR #1240 (Stack #1245, layer 3/7). CI (ci-ok) green and guided-review verified ready; awaiting human review and merge.
