---
type: is
id: is-01mb7f8891byc5xdyyqwc5dwg6
title: Stabilize connectivity-chrome Scenario 1 header tape glide against wall-clock bucket phase
kind: bug
status: closed
priority: 2
version: 4
delegate: antigravity-52589921@spud10.local
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
review: null
created_at: 2027-01-01T01:53:55.488Z
updated_at: 2027-01-01T02:15:22.406Z
started_at: 2027-01-01T01:54:05.759Z
closed_at: 2027-01-01T02:15:22.406Z
close_reason: "Merged to main via PR #1399: stabilized connectivity-chrome Scenario 1 glide phase at dpr=1 and test_pulse_chrome 02:00-02:10 UTC date boundary."
resolution: null
duplicate_of: null
---
In tests/dom/connectivity-chrome.mjs Scenario 1, injecting slotOffsetMs: 250 at the server's live headSlot caused health-status.js smooth phase convergence + monotonic lastPosMs clamping whenever the live server sat in [5000, 5249] ms of a 10 s bucket, freezing tx=-2 at dpr=1 past the 4.5 s glide timeout. Advance synthetic headSlot by +2 with slotOffsetMs: 1200 so ingest always hard-reanchors cleanly forward and crosses the first 1 px glide boundary in ~467 ms regardless of wall-clock time.

## Notes

PR https://github.com/jlevy/metabrowser/pull/1399
