---
type: is
id: is-01mba2sfjkw0x1280wq437t0x6
title: "PR #1441 A1: Warm no-op fast path serves stale complete=False and deleted files on restart"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-45dc2c15@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:13:51.824Z
updated_at: 2027-01-02T03:10:26.142Z
started_at: 2027-01-02T02:14:03.694Z
closed_at: 2027-01-02T03:10:26.142Z
close_reason: "Fixed A1 in 184aac13c: gated warm fast path on previous.complete or prior_listing_stamps is not None; confirmed by test_restart_after_incomplete_scan_recovers_deleted_oversized_schema_record_and_large_file"
resolution: null
duplicate_of: null
---
Severity: Blocker. PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Location: src/metabrowser/builtin_plugins/softschema/indexer.py:1764-1787. Gate warm no-op fast path on (previous.complete or prior_listing_stamps is not None) and prevent fallback to _known_stamps when previous.complete is False.
