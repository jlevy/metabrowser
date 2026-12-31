---
type: is
id: is-01mb521j8vb6wqnzhq170kpz7p
title: "PR #1353 A3: Fix factual discrepancies in arch-sqlite.md against src/metabrowser/"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-5b14454c@spud10.local
labels: []
dependencies: []
parent_id: is-01mb51b5d80taf95rc8w6nfa3a
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:24:35.993Z
updated_at: 2026-12-31T03:41:33.261Z
started_at: 2026-12-31T03:26:36.267Z
closed_at: 2026-12-31T03:41:33.261Z
close_reason: "Fixed in commit 45faa0960ed95ca09ab1bd3ee8e9bf7c8bdcc91e on PR #1353; verified locally (make format, make lint-check, 56 pytest tests) and on CI run 52895009223 (ci-ok green)."
resolution: null
duplicate_of: null
---
Severity: Medium. PR #1353 Review A (https://github.com/jlevy/metabrowser/pull/1353#pullrequestreview-6569737225). Locations: docs/project/architecture/arch-sqlite.md:31,56,91-101,145,207-225,360,378-380; docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md:139-140. Fix Codex open_readonly thread model, §3 pool vs caller schema admission scope, open_plugin_cache skipping probe_application_cache, and user SQLite magic header + .db3/.s3db matching.
