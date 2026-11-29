---
type: is
id: is-01m8k5g17sdwc8vm846x0tszt9
title: Refine Values disclosure, previews, and notice actions
kind: task
status: in_progress
priority: 2
version: 12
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
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T08:07:12.361Z
updated_at: 2026-11-29T08:46:50.427Z
started_at: 2026-11-29T08:08:22.893Z
---
Make a branch preview and chevron one flat toggle. Draw bounded format-aware previews independently of inline expansion, use muted field labels and counts, and share the notice action layout with View Source.

## Notes

Exact reviewed head 4e25a9127 passed hosted PR CI 46242605604 and all seven guided-review references. Local make verify passed lint and 11,278 parallel tests, with the sole failure the native external-APFS file watcher already tracked in mb-vk94. The isolated same-head watcher test reproduced the native failure and passed with polling. PR CI passed the watcher and every tier without modification. The existing isolated hosted verifier is running complete make verify on the exact head in 46244167966. No workflow change is part of the PR. The installed native app has been relaunched using the updated preview runtime.
