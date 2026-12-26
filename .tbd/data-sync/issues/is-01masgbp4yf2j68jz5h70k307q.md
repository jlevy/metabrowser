---
type: is
id: is-01masgbp4yf2j68jz5h70k307q
title: "Design system harmonization: companion right rails, content-independent vertical spacing, and prose block rhythm"
kind: epic
status: closed
priority: 1
version: 11
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies: []
child_order_hints:
  - is-01masgc3zs0w4wgf3s0r7g3ssh
  - is-01masgc4m6pba72q2tf6zdkxqn
  - is-01masgc591h3p529q85v124w58
  - is-01masgcch59jx1yat2kwd755zr
  - is-01masgckfmf6a6ckeb8e1sxgqp
  - is-01masgctjzjqmw4sbt1dhncmb5
  - is-01masjdhmhn5v347r519t13wec
hold: null
hold_until: null
review: null
created_at: 2026-12-26T15:43:54.524Z
updated_at: 2026-12-26T18:31:45.538Z
started_at: 2026-12-26T16:21:50.580Z
closed_at: 2026-12-26T18:31:45.538Z
close_reason: "Merged in PR #1258 (merge commit 8737b7963, head c3c6e51f3); Round 1 Review A (#pullrequestreview-6516103380), Round 2 Review B (#pullrequestreview-6516226121), Round 3 Review C Approve (#pullrequestreview-6516299634); PR CI 51987649884 and post-merge main CI 51989208345 both passed 100% green."
resolution: null
duplicate_of: null
---
Systematically harmonize all right-placed companion rails (Markdown TOC, Folder Overview About/Legend rails, GitHub PR/Issue metadata rail) under one documented design-system contract, eliminate viewport-height vertical row stretching on short pages, and fix excessive vertical spacing around tables and block elements in prose comments.

## Notes

User guidance: (1) Right rail on PRs/Issues naturally has different internal structure and richer font-weight hierarchy than TOC/Overview rails, but every piece must be drawn from the same shared visual vocabulary (tokens, heading tier, weights, badges/chips/actors, calm ground, dividers, geometry). (2) Audit Document TOC and Overview right rails together, removing the custom wide-band TOC fade-in logic (both Overview README and standalone Documents) in favor of simplicity, consistency, and responsiveness across widths.
