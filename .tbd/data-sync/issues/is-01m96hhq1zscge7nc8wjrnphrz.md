---
type: is
id: is-01m96hhq1zscge7nc8wjrnphrz
title: Reuse the canonical structured Tree throughout Agents Conversation
kind: bug
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-06T20:59:33.866Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47700716961
    at: 2026-12-06T20:59:35.619Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/pull/1091#pullrequestreview-6213172914
    at: 2026-12-06T20:59:35.623Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93vzqzt68kxhh13tfkr5vva
hold: null
hold_until: null
review: null
created_at: 2026-12-06T20:43:24.587Z
updated_at: 2026-12-06T21:05:14.450Z
started_at: 2026-12-06T20:45:29.882Z
closed_at: 2026-12-06T21:05:14.450Z
close_reason: "Implemented and reviewed in PR #1091 at f379a4c44. Chrome verified shared Tree directions in standalone JSON/YAML and Conversation, and first-page overlap without a duplicate request. All 19 hosted verification jobs passed in run 47700716961. Remaining work is tracked in mb-m9uk, mb-erfy, mb-0rm2, and the stack merge blocker in mb-ce2s."
resolution: null
duplicate_of: null
---
Use the shared JSON/YAML Tree for structured tool payloads and other JSON presentations. Verify closed and open chevrons against the standalone file viewer.
