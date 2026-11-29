---
type: is
id: is-01m8j9kg0gdrkprqfxzqvx9wpa
title: Chrome chip audit can sample the Changes toolbar before it is visible
kind: bug
status: in_progress
priority: 1
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-28T23:59:45.678Z
updated_at: 2026-11-29T00:00:51.808Z
started_at: 2026-11-29T00:00:51.807Z
---
Main CI 46202870759 at 5bc6a5f53afe83c94f59c6a20fa5b940cae7ecc0 failed Chrome 3.14t shard 2/5, job 141159434130. test_every_chip_says_whether_it_is_clickable_in_chrome[dark] failed its nonvacuous Changes-tab chip-family assertion: only header chips were measured, with no self button.chip toolbar control (1 of 293 checks failed). No matching known-flake bead was found in open or closed full-text searches after tbd sync, so the run was not rerun.

The fixture currently waits for any .github-pull .chip-group .chip DOM node, while its later shape/hit-test audit excludes invisible or covered controls. Diagnose the exact readiness mismatch and make the smallest fixture correction that waits for the actual Changes toolbar to be ready for measurement. Preserve every measurement assertion and existing time bound. Verify focused real Chrome cases, acquire independent review, and require full exact-head red-main CI before merging.

Failure log: https://github.com/jlevy/metabrowser/actions/runs/46202870759/job/141159434130
