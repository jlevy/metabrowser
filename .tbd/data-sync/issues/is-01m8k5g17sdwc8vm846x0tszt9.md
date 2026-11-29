---
type: is
id: is-01m8k5g17sdwc8vm846x0tszt9
title: Refine Values disclosure, previews, and notice actions
kind: task
status: in_progress
priority: 2
version: 10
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
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T08:07:12.361Z
updated_at: 2026-11-29T08:28:46.641Z
started_at: 2026-11-29T08:08:22.893Z
---
Make a branch preview and chevron one flat toggle. Draw bounded format-aware previews independently of inline expansion, use muted field labels and counts, and share the notice action layout with View Source.

## Notes

PR #960 implements the shared Values rendering and notice actions. The original hosted CI run identified a test inventory entry for the old bordered disclosure class. The test-only follow-up 4e25a9127 updates that inventory, and all 86 design vocabulary tests now pass. The source tree is identical to the version cleared by Astra’s senior and performance reviews. Astra follow-up C clears the exact new head, and all seven guided-review references resolve. Independent checks already passed for Chrome, the 72 projection tests, both UI goldens, the 18-command CLI API golden, parity, and nine Source and Binary SDK checks. The native app is serving the updated preview. Exact hosted CI 46242605604 and local make verify on the corrected commit remain in progress.
