---
type: is
id: is-01ma8wpx2jhxxae3fe4m6z3nne
title: "PR #1135 A3: Fail closed in _is_referenced during post-commit blob unlink"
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
created_at: 2026-12-20T04:52:39.634Z
updated_at: 2026-12-20T05:00:51.342Z
started_at: 2026-12-20T04:54:33.830Z
closed_at: 2026-12-20T05:00:51.342Z
close_reason: "Fixed in c213596b3: switched _is_referenced to catalog_read_v5(..., default=False, strict=True) so transient SQLite/OS errors fail closed in unlink_unreferenced_blob_best_effort; verified by test_step3_blob_unlink_fails_closed_on_transient_sqlite_error"
resolution: null
duplicate_of: null
---
Severity: High. PR #1135 Review A (https://github.com/jlevy/metabrowser/pull/1135#pullrequestreview-6428284040). Location: src/metabrowser/builtin_plugins/github/repo_metadata.py:866-869,964-981. Pass strict=True in _is_referenced so transient SQLite/OS errors do not return False and unlink live blobs.
