---
type: is
id: is-01m8x97y5e4p1jw9av8xhn1nvn
title: test_selected_conversation_can_publish_while_checkout_acquisition_holds_its_turn asserts the PR 10 refresh is already waiting on the store turn without yielding to it
kind: bug
status: closed
priority: 1
version: 4
delegate: claude-code@spud10
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-03T06:25:05.709Z
updated_at: 2026-12-03T21:20:05.788Z
started_at: 2026-12-03T07:38:17.031Z
closed_at: 2026-12-03T21:20:05.787Z
close_reason: Reviewed and merged as jlevy/metabrowser#1041 (df88230e47ad7421f746208092614c7f7f0d4f11); all PR CI unit shards passed.
resolution: null
duplicate_of: null
---
tests/test_github_checkout.py:1299 (in test_selected_conversation_can_publish_while_checkout_acquisition_holds_its_turn) posts a pull-refresh for PR 10, which answers "started" once the refresh is scheduled as a background task, then at once asserts turn._waiting is non-empty. Nothing between the two yields to the event loop or waits for the task to reach StoreTurn's queue, so the assertion depends on scheduling: it failed on CI run for jlevy/metabrowser PR #1011 at 1ee3d235c (unit (3.13, 3/4), job 144055132181) with turn._waiting == []. The same test's earlier check yields with asyncio.sleep(0) first. Fix: wait, with a bounded deadline, until the started refresh is queued on the turn (or expose an event the test can await), rather than asserting at once; then check the test under load (pytest -n with repeats).

## Notes

Fixed in jlevy/metabrowser#1041 (4c32fb160): _queued_at waits on the loop up to 5 s for a job to queue on the store turn; both turn._waiting checks use it. Evidence: with a job's arrival at the turn delayed 10 ms (attic plugin), main's test fails 4/4 cases, the fix passes 4/4; 30/30 under parallel load. Close when CI is green and it merges.
