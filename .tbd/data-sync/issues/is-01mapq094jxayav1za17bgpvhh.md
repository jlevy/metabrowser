---
type: is
id: is-01mapq094jxayav1za17bgpvhh
title: "Address PR #1216 reviews A, B (URL anchor cap, pin preservation, CLI parity)"
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
labels: []
dependencies: []
parent_id: is-01ma7gvaaaagkbeedp2acjebhh
review: null
created_at: 2026-12-25T13:42:17.489Z
updated_at: 2026-12-26T05:35:37.255Z
closed_at: 2026-12-26T05:35:37.255Z
close_reason: "Merged to main in Stack #1217 (#1212-#1216, merge commit 68031bf)"
resolution: null
duplicate_of: null
---

## Notes

PR #1216 (stack/issues-p2-5-url-reduction-cli-and-macos-contract @ 2bdef451b). Formal GitHub Reviews A, B published on PR #1216. Fix:
- A1: 20-digit comment anchor regex in urls.py.
- A2: Preserve pin for repo-wide /issues and /pulls in source_routes.py.
- A3: Fix double-# in selection_banner.
- A4: Add comment_anchor to fetch --json.
- A5: Return unsupported_github_url for /issues/assigned.
