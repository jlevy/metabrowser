---
type: is
id: is-01mb4r0khpp7hd8cmpcydnde7e
title: "PR #1342 A1, C2: Fix JSONC size-limit error message and UTF-8 BOM handling in structured/parser.py"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
review: null
created_at: 2026-12-31T00:29:18.772Z
updated_at: 2026-12-31T01:12:16.302Z
started_at: 2026-12-31T00:29:21.063Z
closed_at: 2026-12-31T01:12:16.302Z
close_reason: "Fixed in commit a132d9bb3 on PR #1342; all 25/25 CI checks green and marked disposition replies posted."
resolution: null
duplicate_of: null
---
Review A (A1 Blocker, https://github.com/jlevy/metabrowser/pull/1342#pullrequestreview-6567692027) and Review C (C2 High, https://github.com/jlevy/metabrowser/pull/1342#pullrequestreview-6568009787). structured/parser.py:263-286: strip exc.msg from StructuredBudgetError, strip leading UTF-8 BOM before json.loads, and keep clear syntax errors for non-JSONC syntax failures > JSONC_MAX_BYTES.
