---
type: is
id: is-01m8j50ed08390hhrzagr165ya
title: Share the existing PDF render and sandbox probe child lifecycle
kind: task
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-11-12-plugin-sources.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/945
    at: 2026-11-28T22:44:36.192Z
labels: []
dependencies:
  - type: blocks
    target: is-01m8bfwyrthng58j0rn5mjw2q5
parent_id: is-01m78ftefp9ks9100ebsm7sm29
created_at: 2026-11-28T22:39:27.132Z
updated_at: 2026-11-28T23:12:58.816Z
closed_at: 2026-11-28T23:12:58.808Z
close_reason: "Implemented on #945, independently reviewed, verified on macOS, and hosted CI passed for e4de7d793."
resolution: null
duplicate_of: null
---
Extract the existing POSIX pipe session launch and cleanup from the PDF render and real sandbox probe. Preserve PDF policy, limits, deadlines, and fail-closed behavior. No foreign plugin code or policy migration is included.
