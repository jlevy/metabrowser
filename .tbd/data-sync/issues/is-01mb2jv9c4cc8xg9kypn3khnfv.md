---
type: is
id: is-01mb2jv9c4cc8xg9kypn3khnfv
title: FDU-backed Code tab plugin and folder tab seams
kind: epic
status: closed
priority: 2
version: 17
spec_path: docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies: []
child_order_hints:
  - is-01mb3skacdp6z4722mn94pfpns
  - is-01mb3skf4reg2dzyb3479w9wwc
  - is-01mb3skmnqv8bj80fn3aq5aysc
  - is-01mb3smc19zkv0kzpmnrb51eed
  - is-01mb3sme63w8bgmmhba3sv0m9s
  - is-01mb3smg958nz3m4ny46dxnd27
  - is-01mb3smh7a3ex8fqfr8q7h1smh
  - is-01mb3smkc4mhkfff7vkgd5dfz9
  - is-01mb3smmgkhtw99xvsmstadth0
  - is-01mb3smncq6xrjb1b75556yngr
  - is-01mb3smp7k89k5ht7w7wjdh90h
hold: null
hold_until: null
review: null
created_at: 2026-12-30T04:20:32.771Z
updated_at: 2026-12-30T19:47:38.829Z
started_at: 2026-12-30T15:40:45.941Z
closed_at: 2026-12-30T19:47:38.829Z
close_reason: "Completed Phase 1 (stack #1326, PRs #1323-#1325, merged 31208f5) and Phase 2 (stack #1330, PRs #1327-#1329, merged 0eae095); post-MVP Folder Overview mini-section remains tracked in deferred bead mb-1szj."
resolution: null
duplicate_of: null
---
Build the zero-dependency built-in code_analysis plugin backed by external fdu >= 0.8.0 CLI (fdu.report/14 metrics + fdu.graph/1 code-structure graphs) as a dedicated Code folder tab (ignored=exclude default) with three vizz-inspired visualizations and five general folder-tab SDK / macOS ToolPaths seam upgrades per docs/project/specs/active/plan-2026-12-29-fdu-code-analysis-extension.md. Overview mini-section deferred post-MVP; decoupled from mb-14ro and linked to upstream jlevy/fdu#516.

## Notes

Phase 1 formal GitHub stack #1326 (merged): PR #1323 (availability/tool seams/macOS thin UI), PR #1324 (fdu status/self-disable/ToolPaths), PR #1325 (fdu.report/14 & fdu.graph/1 backend). Phase 2 formal GitHub stack #1330: PR #1327 (Code tab KPIs & 11 FDU tables), PR #1328 (Canvas2D host, Terrain, Bow-Tie), PR #1329 (Karyotype #Lstart-Lend, Chrome paint check, docs).
