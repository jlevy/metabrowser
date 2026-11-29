---
type: is
id: is-01m8k5g17sdwc8vm846x0tszt9
title: Refine Values disclosure, previews, and notice actions
kind: task
status: closed
priority: 2
version: 15
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/960
    at: 2026-11-29T08:19:47.224Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/960#pullrequestreview-6102063582
    at: 2026-11-29T08:23:04.772Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46242010435
    at: 2026-11-29T08:23:05.671Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46242605604
    at: 2026-11-29T08:28:44.767Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/960#pullrequestreview-6102071254
    at: 2026-11-29T08:28:45.584Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/960#pullrequestreview-6102079379
    at: 2026-11-29T08:28:45.585Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46244167966
    at: 2026-11-29T08:46:50.011Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/9739825f171bfa98c0b5426da88048eaa533b815
    at: 2026-11-29T09:20:59.212Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46246923391
    at: 2026-11-29T09:20:59.221Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T08:07:12.361Z
updated_at: 2026-11-29T09:29:34.283Z
started_at: 2026-11-29T08:08:22.893Z
closed_at: 2026-11-29T09:29:34.282Z
close_reason: "Merged as PR #960. Astra senior, performance, and exact-head follow-up reviews cleared. Full hosted make verify 46244167966 and post-merge main CI 46246923391 passed. Confirmed the native preview serves the exact merged renderer."
resolution: null
duplicate_of: null
---
Make a branch preview and chevron one flat toggle. Draw bounded format-aware previews independently of inline expansion, use muted field labels and counts, and share the notice action layout with View Source.

## Notes

PR #960 merged as 9739825f1 after the exact 4e25a9127 candidate passed full hosted make verify in 46244167966. Verified the merged tree matches the reviewed and tested tree. The full gate passed 11,216 unit tests, 78 serial tests, 93 Chrome tests, 167 golden files and 1,235 golden commands, audits, distribution inspection, and installed-wheel smoke. Local external APFS watcher behavior remains under mb-vk94. Post-merge main CI is 46246923391. Native app preview is active and serves the updated renderer.
