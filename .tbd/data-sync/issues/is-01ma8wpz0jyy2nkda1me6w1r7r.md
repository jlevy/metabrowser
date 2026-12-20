---
type: is
id: is-01ma8wpz0jyy2nkda1me6w1r7r
title: "PR #1135 A7: Validate parsed.port in safe_http_url"
kind: bug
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
created_at: 2026-12-20T04:52:41.617Z
updated_at: 2026-12-20T05:00:52.898Z
started_at: 2026-12-20T04:54:35.262Z
closed_at: 2026-12-20T05:00:52.898Z
close_reason: "Fixed in c213596b3: validated parsed.port (rejecting invalid/out-of-range/zero ports) in safe_http_url; verified by test_safe_http_url_accepts_only_clean_http_and_https"
resolution: null
duplicate_of: null
---
Severity: Low. PR #1135 Review A (https://github.com/jlevy/metabrowser/pull/1135#pullrequestreview-6428284040). Location: src/metabrowser/builtin_plugins/github/repo_metadata.py:360-366. Access parsed.port inside ValueError try/except to reject malformed ports like :99999 or :abc.
