---
type: is
id: is-01m8xcc1r8myxd17bvxqcmevj8
title: Render Mermaid diagrams in Markdown Full view
kind: task
status: closed
priority: 2
version: 9
spec_path: docs/project/specs/done/plan-2026-08-21-mermaid-diagram-rendering.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1092
    at: 2026-12-04T20:00:42.023Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m9186qegxafnveks9cm1z78a
parent_id: is-01m8xcc180grb24bb1vx2ft9q3
hold: null
hold_until: null
review: null
created_at: 2026-12-03T07:19:46.182Z
updated_at: 2026-12-04T20:31:46.227Z
started_at: 2026-12-04T18:24:58.115Z
closed_at: 2026-12-04T20:31:46.226Z
close_reason: "Merged #1092 and #1093 as a5e4d53 with both main and candidate CI green, including macOS app contract validation, and independent senior and security review. The development preview serves the same runtime. Complete-document Full, math, and commit parity remain tracked in their own phase."
resolution: null
duplicate_of: null
---
Follow up on mb-pla2. The current comparison renderer displays Mermaid fences as text even in Full. Mount the shared Mermaid renderer for the complete document in Full, using the existing inert rendering path for untrusted comparison content and the standard source controls and fallback.

Verify that a changed diagram and an unchanged diagram both draw as diagrams in Full at the selected comparison revision. Check a diagram that mounts after scrolling in a long document. Preserve review access to the Mermaid source in Diff and Source. Use a public fixture and document the Full behavior in the comparison guide and Mermaid plan.

## Notes

Senior and security approved exact runtime in #1092. Unit and admitted-Git CI caught one stale app contract snapshot of diff plugin requires. Actual contract recorder refreshed only markdown dependency; focused exact contract passed. 571b4b557 is rebased onto merged chip PR and repinned.
