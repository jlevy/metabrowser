---
type: is
id: is-01ma8wpzym1z81e5ng9ks03w3z
title: "PR #1135 A9: Check asked_repository via repository.id and bound RepositoryLicense.spdx_id"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-c7077750@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8wpedymmp1sewnsmmc5cz7
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:52:42.579Z
updated_at: 2026-12-20T05:00:53.640Z
started_at: 2026-12-20T04:54:35.993Z
closed_at: 2026-12-20T05:00:53.640Z
close_reason: "Fixed in c213596b3: selected repository.id in REPO_PULSE_META_QUERY, validated via asked_repository against catalog repository_id, and bounded RepositoryLicense.spdx_id to 128 escaped bytes; verified by test_parse_and_refresh_validate_repository_id_and_bound_license_spdx"
resolution: null
duplicate_of: null
---
Severity: Suggestion. PR #1135 Review A (https://github.com/jlevy/metabrowser/pull/1135#pullrequestreview-6428284040). Location: src/metabrowser/builtin_plugins/github/repo_metadata.py:145-146,216,567-583. Select repository.id in REPO_PULSE_META_QUERY, validate via asked_repository against catalog repository_id, and bound RepositoryLicense.spdx_id.
