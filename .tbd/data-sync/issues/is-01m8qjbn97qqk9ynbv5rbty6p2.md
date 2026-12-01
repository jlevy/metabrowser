---
type: is
id: is-01m8qjbn97qqk9ynbv5rbty6p2
title: Use consistent notices and loading progress on GitHub stack pages
kind: bug
status: in_progress
priority: 2
version: 4
spec_path: docs/design-system.md
refs:
  - kind: pr
    url: https://github.com/jlevy/fdu/pull/219
    at: 2026-12-01T01:12:24.990Z
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-01T01:08:58.277Z
updated_at: 2026-12-01T01:12:26.219Z
started_at: 2026-12-01T01:08:59.039Z
---
On real fdu PR stacks, skipped-member and comparison-fetching messages appear as colored document text. Use shared, boxed notice styling for actionable stack-integrity and comparison notices. Render transient fetching with the shared delayed loading pattern and a progress bar when work is in flight. Audit the other stack status variants for the same inline-message pattern. Preserve current comparison semantics, member information and accessible actions. Prove the observed fdu case and the generic variants with the production browserless transcript and focused browser checks.

## Notes

Confirmed GitHub stack 228 in public jlevy/fdu for the reported #218, #219 and #220. Implementation is isolated in codex/stack-status-notices. Astra reviewed the shared notice and loading conventions, recommended boxed notices and direct links to each omitted pull request Changes tab, and specified accessible indeterminate progress after the shared quiet delay. The existing stack semantics and retained comparison remain part of the acceptance tests.
