---
type: is
id: is-01m8xcc1r8myxd17bvxqcmevj8
title: Render Mermaid diagrams in Markdown Full view
kind: task
status: in_progress
priority: 2
version: 7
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
created_at: 2026-12-03T07:19:46.182Z
updated_at: 2026-12-04T20:00:42.024Z
started_at: 2026-12-04T18:24:58.115Z
---
Follow up on mb-pla2. The current comparison renderer displays Mermaid fences as text even in Full. Mount the shared Mermaid renderer for the complete document in Full, using the existing inert rendering path for untrusted comparison content and the standard source controls and fallback.

Verify that a changed diagram and an unchanged diagram both draw as diagrams in Full at the selected comparison revision. Check a diagram that mounts after scrolling in a long document. Preserve review access to the Mermaid source in Diff and Source. Use a public fixture and document the Full behavior in the comparison guide and Mermaid plan.

## Notes

Reproduced on the exact runtime tree of c28b4a061aedfe261b8632843956265df4a4bf74 with a public synthetic document using the same final bytes in standalone Document and the production Docs Full interface. Standalone under the untrusted origin loaded two Mermaid SVG images (440×144 and 248×232); Full displayed both changed and unchanged fences as source, no Mermaid markers or figures and no console errors. The comparison Markdown engine explicitly disables diagrams and math, clears fence languages, and Full still mounts comparison blocks. Standalone invokes the shared diagram renderer after final KPress rendering. Keep the general Full/Document parity contract in mb-oj6w. This pass checked status; implementation remains open.
