---
type: is
id: is-01ma8wpy1bny4jkb8fmpgx1kf0
title: "PR #1135 A5: Add monotonic observed_at guard in publish_repo_metadata"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-c7077750@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8wpedymmp1sewnsmmc5cz7
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:52:40.618Z
updated_at: 2026-12-20T05:00:52.131Z
started_at: 2026-12-20T04:54:34.537Z
closed_at: 2026-12-20T05:00:52.131Z
close_reason: "Fixed in c213596b3: added monotonic observed_at guard inside publish_repo_metadata BEGIN IMMEDIATE for non-rate-limit commits; verified by test_publish_repo_metadata_rejects_older_observed_at_writers"
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1135 Review A (https://github.com/jlevy/metabrowser/pull/1135#pullrequestreview-6428284040). Location: src/metabrowser/builtin_plugins/github/repo_metadata.py:884-955. Reject strictly older non-rate-limit commits inside BEGIN IMMEDIATE when existing observed_at > stamp.at.
