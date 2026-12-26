---
type: is
id: is-01masgc4m6pba72q2tf6zdkxqn
title: Fix excessive vertical spacing above/below tables and blocks in PR/Issue prose comments and preserve heading proximity
kind: bug
status: closed
priority: 1
version: 4
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01masgctjzjqmw4sbt1dhncmb5
parent_id: is-01masgbp4yf2j68jz5h70k307q
hold: null
hold_until: null
review: null
created_at: 2026-12-26T15:44:09.349Z
updated_at: 2026-12-26T18:31:45.496Z
started_at: 2026-12-26T16:21:50.626Z
closed_at: 2026-12-26T18:31:45.496Z
close_reason: "Merged in PR #1258 (merge commit 8737b7963, head c3c6e51f3); Round 1 Review A (#pullrequestreview-6516103380), Round 2 Review B (#pullrequestreview-6516226121), Round 3 Review C Approve (#pullrequestreview-6516299634); PR CI 51987649884 and post-merge main CI 51989208345 both passed 100% green."
resolution: null
duplicate_of: null
---
Root cause: KPress components.css sets .kpress-table-wrap { margin: 2rem 0 } (32px top/bottom) and blockquote/.kpress-diagram/.kpress-figure { margin: 1.5rem 0 } (24px) versus p/pre { margin-block: 0.75rem } (12px) and h3/h4 { margin-bottom: 0.7rem }. Inside compact .chrome-prose/.github-pull-text cards this creates ~2.7x normal block voids above/below tables, fails to collapse inside nested <details>/<blockquote>/<li> (up to 48px), and breaks the heading proximity rule (h3 has 1.4rem above vs. 2rem below to a following table; h4 has 1rem above vs. 2rem below). Fix: systematically audit all KPress block margins inside .chrome-prose and documents, tighten compact prose block rhythm and heading+table/blockquote/diagram adjacency, document in docs/design-system.md, and extend Chrome heading-proximity tests to cover h2..h6 followed by tables, blockquotes, code blocks, lists, and diagrams.
