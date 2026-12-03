---
type: is
id: is-01m8x5j9q0vbmeezgx5nj06qkc
title: Ship standalone nosniff protection for data-hook responses
kind: bug
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-11-12-plugin-sources.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1037
    at: 2026-12-03T05:29:09.240Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47042668753
    at: 2026-12-03T05:29:09.241Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8bfx06xz0wsd6rvtr586jbg
hold: null
hold_until: null
review: null
created_at: 2026-12-03T05:20:50.911Z
updated_at: 2026-12-03T05:49:09.896Z
started_at: 2026-12-03T05:22:35.168Z
closed_at: 2026-12-03T05:49:09.895Z
close_reason: "Independent eight-file patch #1037 merged at 92c47ecd after exact Astra signoff, 15 focused checks, full hosted CI, four validated guide steps, and green main."
resolution: null
duplicate_of: null
---
Extract only public PR #947 commits 98114e57a4af08fa7ee209ee2cddb73b8fd1b764 and ff57c89f99b64b7f7d07ad519f63c5595309f637 onto current main as one independent focused fix. The host sets X-Content-Type-Options: nosniff on data-hook responses while preserving existing streaming bodies, 304 responses, compressed diff headers, verified GitHub headers, plugin CSP, and headerless ASGI responses. Include the reviewed regression tests, plugin/security documentation, and CLI changelog fragment. Keep the broader mb-x1j5 response-header policy and its inventory/worker transport work open; do not modify or merge original PR #947 or its stack.

## Notes

Standalone draft PR #1037: https://github.com/jlevy/metabrowser/pull/1037. Exact head 7bf2d75f82f1b757cc0d64bf2139398bac415520 on main c6783877824af47bc5725c5dca5d2659c5e93e1c. Exactly 8 files, 119 additions, no deletions; patch-id 13236b7cd1ad7c6bcf6bc897ec4c0831bcbcc655 matches the two reviewed #947 commits. Focused fixture run: 15 passed in 10.22s, covering plugin contract, gzip comparison cache, and verified GitHub polling. Changed-file Ruff lint passed and 4 files already formatted; git diff --check passed. Production pull-refresh route succeeded with matching comparison pins; production guided-review steps 1 through 4 are ready, all 7 changed-file references ready, no authoring warnings. The sole cross-PR reference (#947) is not_cached, allowed by the guide contract. Guide checks used the existing small stack-guide cache and borrowed checkout objects; no full clone. Full hosted CI run 47042668753 remains pending: https://github.com/jlevy/metabrowser/actions/runs/47042668753. At handoff lint, distribution, plan, demo, one golden shard, and one admitted-Git shard passed; remaining matrix jobs running, no failures observed. External scratch volume unavailable, so no local build, install, or broad gate; existing environment used with no-sync/offline and small explicit approved temporary fixtures, retaining only failures. Only this branch pushed; original PR #947 and its parent stack unchanged. Broader mb-x1j5 response-header work remains open. Parent agent resumes CI watch and review; do not merge on this handoff.
