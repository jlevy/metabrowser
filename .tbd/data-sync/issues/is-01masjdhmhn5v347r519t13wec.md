---
type: is
id: is-01masjdhmhn5v347r519t13wec
title: Harmonize Document TOC and Overview right rails (remove custom TOC fade-in, fix 70rem overflow cap, in-flow legend track, and rail alignment)
kind: task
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
created_at: 2026-12-26T16:19:52.593Z
updated_at: 2026-12-26T18:31:45.510Z
started_at: 2026-12-26T16:21:50.650Z
closed_at: 2026-12-26T18:31:45.510Z
close_reason: "Merged in PR #1258 (merge commit 8737b7963, head c3c6e51f3); Round 1 Review A (#pullrequestreview-6516103380), Round 2 Review B (#pullrequestreview-6516226121), Round 3 Review C Approve (#pullrequestreview-6516299634); PR CI 51987649884 and post-merge main CI 51989208345 both passed 100% green."
resolution: null
duplicate_of: null
---
Unify Document TOC (standalone Markdown & Overview README) and Overview right rails (Repo Pulse About rail, File Overview legend rail) onto the shared Companion Rail contract: (1) remove the custom wide-band chrome-reveal-fade-in animation on .metabrowser-kpress-host .kpress-toc in static/styles.css (and simplify bespoke --toc-drawer-opacity / @starting-style fade overrides) so all docked right rails appear immediately and consistently across resizes, nav collapses, Documents, and Overview, updating docs/design-system.md; (2) cap --folder-overview-card-width at min(var(--folder-overview-measure), calc(100% - 18rem)) when a companion rail is present at >= 70rem so Repo Pulse and File Overview rails never overflow #preview-pane or misalign from README TOC on wide --doc-max-chars settings; (3) move File Overview's .file-type-summary-share off position: absolute onto an in-flow companion-rail grid track so tall legends never collide with the README TOC below; and (4) align the text start edge across Repo Pulse About, File Overview legend, Document/README TOC, and GitHub metadata rail.
