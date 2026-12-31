---
type: is
id: is-01m7ezshzwvgr17jz8fkawd3hz
title: "H112: one surface store — each subject renders into its own kept host, so a return makes no request and shows next frame"
kind: task
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-11-14-performance-campaigns.md
labels: []
dependencies:
  - type: blocks
    target: is-01m774r8p6ht39jjcf8sj2fejk
  - type: blocks
    target: is-01m7exbshjz1sx7r322nye458d
  - type: blocks
    target: is-01m7d6qy7eb6m07raw2ct53hpg
  - type: blocks
    target: is-01m7h2cg4kp42ae0rfjfeprgdd
parent_id: is-01m774q0ep0jq6vhb790rart0v
review: null
created_at: 2026-11-15T06:54:53.434Z
updated_at: 2026-12-31T02:09:42.929Z
closed_at: 2026-12-31T02:09:42.929Z
close_reason: "Shipped in Phase 2 (Stack #1314 b976ef698 and Stack #1321 5dd939056): MetabrowserSurfaceStore two-tier connected-hidden and detached LRU surface retention across tabs, files, commits, PRs, Stacks, Issues, and lists."
resolution: null
duplicate_of: null
---
Architecture review R1 (2026-11-14). Merges H95, H98, H99 (a), H100 and H105, and takes H108's Changes half. Lettered verdicts (a) layout passes per mount 2 → 1, (b) requests before ready on revisits → 0, (c) revisit painted ready ≤ 47 ms (≤ 63 for the 13,000-element source view), (d) Changes and each tab's landing mounted at idle. Needs recorder revision 6 (mb-tpol) and a layout-pass count. Reserved exp-092. Registry row H112.
