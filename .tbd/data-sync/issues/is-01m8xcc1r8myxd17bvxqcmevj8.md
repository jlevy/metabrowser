---
type: is
id: is-01m8xcc1r8myxd17bvxqcmevj8
title: Render Mermaid diagrams in Markdown Full view
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/done/plan-2026-08-21-mermaid-diagram-rendering.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8xcc180grb24bb1vx2ft9q3
hold: null
hold_until: null
created_at: 2026-12-03T07:19:46.182Z
updated_at: 2026-12-04T18:24:58.116Z
started_at: 2026-12-04T18:24:58.115Z
---
Follow up on mb-pla2. The current comparison renderer displays Mermaid fences as text even in Full. Mount the shared Mermaid renderer for the complete document in Full, using the existing inert rendering path for untrusted comparison content and the standard source controls and fallback.

Verify that a changed diagram and an unchanged diagram both draw as diagrams in Full at the selected comparison revision. Check a diagram that mounts after scrolling in a long document. Preserve review access to the Mermaid source in Diff and Source. Use a public fixture and document the Full behavior in the comparison guide and Mermaid plan.
