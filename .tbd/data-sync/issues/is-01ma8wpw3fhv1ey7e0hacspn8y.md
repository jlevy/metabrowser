---
type: is
id: is-01ma8wpw3fhv1ey7e0hacspn8y
title: "PR #1135 A1: JSON-escaped sizing and pre-stage blob cap for release notes"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-c7077750@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8wpedymmp1sewnsmmc5cz7
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:52:38.638Z
updated_at: 2026-12-20T05:00:50.556Z
started_at: 2026-12-20T04:54:33.117Z
closed_at: 2026-12-20T05:00:50.556Z
close_reason: "Fixed in c213596b3: switched repo_metadata text bounds and spillover to escaped_size/cut_escaped and enforced pre-stage _RELEASE_NOTES_BLOB_MAX_BYTES cap; verified by test_json_escaped_release_notes_bound_spilled_changelog_and_escaped_inline"
resolution: null
duplicate_of: null
---
Severity: High. PR #1135 Review A (https://github.com/jlevy/metabrowser/pull/1135#pullrequestreview-6428284040). Location: src/metabrowser/builtin_plugins/github/repo_metadata.py:466-482,793-798,857-859. Use escaped_size/cut_escaped for spillover threshold, inline excerpts, and ReleaseNotesBlob body plus pre-stage serialized blob byte-cap check.
