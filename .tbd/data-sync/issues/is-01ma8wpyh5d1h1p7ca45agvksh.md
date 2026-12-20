---
type: is
id: is-01ma8wpyh5d1h1p7ca45agvksh
title: "PR #1135 A6: Prevent cross-reader payload leakage with _UNWRITTEN stamps"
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
created_at: 2026-12-20T04:52:41.124Z
updated_at: 2026-12-20T05:00:52.527Z
started_at: 2026-12-20T04:54:34.903Z
closed_at: 2026-12-20T05:00:52.527Z
close_reason: "Fixed in c213596b3: treated reader-mismatched _UNWRITTEN failure stamps as absent in repo_metadata_envelope so another reader's private payload is never leaked; verified by test_repo_metadata_envelope_does_not_leak_other_readers_payload_on_unwritten_failure"
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1135 Review A (https://github.com/jlevy/metabrowser/pull/1135#pullrequestreview-6428284040). Location: src/metabrowser/builtin_plugins/github/repo_metadata.py:1105-1131. Treat snapshot as absent when stamp.reader is not None and stamp.reader != loaded.reader.
