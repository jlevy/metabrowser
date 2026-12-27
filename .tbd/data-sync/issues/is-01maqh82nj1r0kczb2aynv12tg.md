---
type: is
id: is-01maqh82nj1r0kczb2aynv12tg
title: Contributors says Unlinked before GitHub has answered
kind: bug
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T21:20:55.986Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-25T21:27:15.199Z
closed_at: 2026-12-26T06:51:31.076Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1237 (05df6ab6b), 2026-12-26.
resolution: null
duplicate_of: null
---
Found 2026-12-25 by running the real server (fake gh) and Chromium on main b58ec20d4. Every row reads Unlinked while the first job runs, and stays so under a hold with no notice or Retry. contributors-model.js sets unlinked from a missing login. The envelope already tells the cases apart: attributions_by_oid holds null only when GitHub confirmed there is no account, and has no key while unknown. Same family as mb-oy3b.

## Notes

Fixed in https://github.com/jlevy/metabrowser/pull/1237 (3d7b8efd5), 2026-12-26. Waiting for an independent review and CI.
