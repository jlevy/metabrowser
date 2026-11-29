---
type: is
id: is-01m8j9kg0gdrkprqfxzqvx9wpa
title: Chrome chip audit can sample the Changes toolbar before it is visible
kind: bug
status: closed
priority: 1
version: 7
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/952
    at: 2026-11-29T00:11:17.281Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8hmakgyx3k77mn13v0yj6ek
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-28T23:59:45.678Z
updated_at: 2026-11-29T00:43:26.698Z
started_at: 2026-11-29T00:00:51.807Z
closed_at: 2026-11-29T00:43:26.697Z
close_reason: "Fixed by PR #952, head c2630ad947e4a199fff451bff8516d33febb023b, merged as9237538d7f54e73d74dc714534e72db4dfd24185. Independent senior A approved with no findings; PR CI46204911723 passed with exact latest-main-red proof. Postmerge main CI46206054474 passed all20Chrome shards, confirming this regression fixed; its separate unit3.14t deadline/RSS fixture failure is tracked as mb-2whl."
resolution: null
duplicate_of: null
---
Main CI 46202870759 at 5bc6a5f53afe83c94f59c6a20fa5b940cae7ecc0 failed Chrome 3.14t shard 2/5, job 141159434130. test_every_chip_says_whether_it_is_clickable_in_chrome[dark] failed its nonvacuous Changes-tab chip-family assertion: only header chips were measured, with no self button.chip toolbar control (1 of 293 checks failed). No matching known-flake bead was found in open or closed full-text searches after tbd sync, so the run was not rerun.

The fixture currently waits for any .github-pull .chip-group .chip DOM node, while its later shape/hit-test audit excludes invisible or covered controls. Diagnose the exact readiness mismatch and make the smallest fixture correction that waits for the actual Changes toolbar to be ready for measurement. Preserve every measurement assertion and existing time bound. Verify focused real Chrome cases, acquire independent review, and require full exact-head red-main CI before merging.

Failure log: https://github.com/jlevy/metabrowser/actions/runs/46202870759/job/141159434130

## Notes

Focused fixture fix c2630ad947e4a199fff451bff8516d33febb023b merged through PR #952 as 9237538d7f54e73d74dc714534e72db4dfd24185. Production first-screen holding class keeps the mounted toolbar visibility:hidden; the fixture now waits for its real toolbar button to pass checkVisibility before the unchanged audit. Both light/dark Chrome cases passed locally in 119.22 s; normal pre-commit Biome and all three TypeScript gates passed. Independent strong senior review A (gpt-6-astra xhigh), round 1, approved with zero findings or suggestions at the exact head: https://github.com/jlevy/metabrowser/pull/952#pullrequestreview-6100672252. Reviewer independently ran the dark Chrome case (1 passed, 1 deselected). Full PR CI 46204911723 passed all 47 applicable checks, including all 20 Chrome shards on Python 3.12, 3.13, 3.14, 3.14t. Own ci-ok job 141167403865 wrote main-red run=46202870759 head=5bc6a5f53afe83c94f59c6a20fa5b940cae7ecc0 tested=yes; newest main run remained that completed failed attempt at merge. Both live guide steps and references ready. Exact postmerge main CI 46206054474 is running. No assertions, timing bounds, or production code changed. Parent explicitly authorized skipping only the redundant local pre-push quality command; full release make verify remains the release gate.
