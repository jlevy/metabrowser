---
type: is
id: is-01m8xcc1r8myxd17bvxqcmevj8
title: Render Mermaid diagrams in Markdown Full view
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-08-21-mermaid-diagram-rendering.md
labels: []
dependencies: []
parent_id: is-01m8xcc180grb24bb1vx2ft9q3
created_at: 2026-12-03T07:19:46.182Z
updated_at: 2026-12-03T07:19:46.182Z
---
Follow up on mb-pla2. The current comparison renderer displays Mermaid fences as text even in Full. Mount the shared Mermaid renderer for the complete document in Full, using the existing inert rendering path for untrusted comparison content and the standard source controls and fallback.

Verify that a changed diagram and an unchanged diagram both draw as diagrams in Full at the selected comparison revision. Check a diagram that mounts after scrolling in a long document. Preserve review access to the Mermaid source in Diff and Source. Use a public fixture and document the Full behavior in the comparison guide and Mermaid plan.
