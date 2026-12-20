---
type: is
id: is-01ma8wpxhty5361crz32xt7ee5
title: "PR #1135 A4: Include spilled release-notes digests in compute_content_revision"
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
created_at: 2026-12-20T04:52:40.121Z
updated_at: 2026-12-20T05:00:51.744Z
started_at: 2026-12-20T04:54:34.183Z
closed_at: 2026-12-20T05:00:51.744Z
close_reason: "Fixed in c213596b3: included sorted spilled release-notes SHA-256 digests in compute_content_revision; verified by test_compute_content_revision_changes_when_spilled_notes_change_past_excerpt"
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1135 Review A (https://github.com/jlevy/metabrowser/pull/1135#pullrequestreview-6428284040). Location: src/metabrowser/builtin_plugins/github/repo_metadata.py:500-512,688. Include spilled release-notes SHA-256 digests in compute_content_revision so edits past byte 512 update revision and ETag.
